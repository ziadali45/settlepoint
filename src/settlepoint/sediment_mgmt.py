"""Sewer sediment management: survey campaigns and cleansing work.

Flushing routes and one-off sediment observations live in
``flushing``; this module owns the programme around them. A
campaign surveys pipes in one catchment over a stated window, so
repeat campaigns give an accumulation rate per pipe rather than a
single depth. Cleansing priority is a stated weighted score --
bore loss 45, gradient 20, small diameter 15, blockage history
20 -- and a cleansing package snapshots the latest surveyed
depth per pipe so before/after verification is measured against
evidence, not memory.
"""

from __future__ import annotations

from typing import Any

from settlepoint import (
    entities,
    flushing_programme,
    network,
    network_assets,
    queries,
    ranking,
    sediment_surveys,
    specs,
)
from settlepoint.errors import conflict, invalid
from settlepoint.sediment_surveys import list_surveys, record_survey
from settlepoint.store import Store, require_actor

__all__ = ["list_surveys", "record_survey"]

Row = dict[str, Any]
CAMPAIGN_METHODS = ("sonar", "cctv", "manual", "profiling")
CAMPAIGN_STATUSES = specs.CAMPAIGN_STATUSES
CAMPAIGN_TRANSITIONS = specs.CAMPAIGN_TRANSITIONS
CAMPAIGN_REGISTRY = entities.Registry(
    "sediment_campaigns", "sediment campaign", "sediment_campaign"
)
_CAMPAIGN_SELECT = (
    "SELECT c.*, COUNT(s.code) AS surveyed_pipes,"
    " COALESCE(SUM(s.surveyed_length_m), 0) AS surveyed_length_m,"
    " AVG(100.0 * s.depth_mm / p.diameter_mm) AS mean_depth_pct"
    " FROM sediment_campaigns c"
    " LEFT JOIN sediment_surveys s ON s.campaign_code = c.code"
    " LEFT JOIN pipe_segments p ON p.code = s.pipe_code"
)


def _dress_campaign(row: Row) -> Row:
    row["surveyed_length_m"] = round(float(row["surveyed_length_m"]), 2)
    row["mean_depth_pct"] = (
        round(float(row["mean_depth_pct"]), 2) if row["mean_depth_pct"] is not None else None
    )
    row["coverage_pct"] = ranking.pct(int(row["surveyed_pipes"]), int(row["target_pipes"]))
    return row


def refuse_decommissioned(catchment: Row) -> None:
    """Campaigns and packages alike refuse a decommissioned catchment."""
    if catchment["status"] == "decommissioned":
        raise conflict(f"catchment {catchment['code']} is decommissioned")


def create_campaign(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    campaign_name: str,
    campaign_starts_on: str,
    campaign_ends_on: str,
    campaign_method: str,
    campaign_target_pipes: int,
) -> Row:
    """Open a planned survey campaign over one catchment window."""
    starts = specs.parse_date(campaign_starts_on, "starts_on")
    ends = specs.parse_date(campaign_ends_on, "ends_on")
    if ends < starts:
        raise invalid("ends_on", "must not precede starts_on")
    values = {
        "name": specs.require_text(campaign_name, "name"),
        "starts_on": starts.isoformat(),
        "ends_on": ends.isoformat(),
        "method": specs.require_choice(campaign_method, CAMPAIGN_METHODS, "method"),
        "target_pipes": specs.require_whole(campaign_target_pipes, "target_pipes", 1, 100000),
        "status": "planned",
    }

    return entities.create_child_entity(
        store,
        require_actor(actor),
        CAMPAIGN_REGISTRY,
        specs.require_code(code),
        network.get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_campaign,
        audit_prefix="catchment",
        check=refuse_decommissioned,
    )


def get_campaign(store: Store, code: str) -> Row:
    row = queries.code_row(
        store, _CAMPAIGN_SELECT + " WHERE c.code = ? GROUP BY c.code", "sediment campaign", code
    )
    return _dress_campaign(row)


def list_campaigns(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    rows = queries.plant_status_rows(
        store,
        _CAMPAIGN_SELECT
        + " WHERE (? IS NULL OR c.catchment_code = ?) AND (? IS NULL OR c.status = ?)"
        " GROUP BY c.code ORDER BY c.catchment_code, c.starts_on, c.code",
        catchment_code,
        status,
        CAMPAIGN_STATUSES,
    )
    return [_dress_campaign(row) for row in rows]


def set_campaign_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, CAMPAIGN_STATUSES, "status")
    with store.transaction():
        campaign = get_campaign(store, code)
        if target == "complete" and int(campaign["surveyed_pipes"]) == 0:
            raise conflict("a campaign with no surveys cannot be completed")
        return entities.set_status(
            store,
            actor,
            CAMPAIGN_REGISTRY,
            CAMPAIGN_TRANSITIONS,
            CAMPAIGN_STATUSES,
            get_campaign,
            code,
            target,
        )


# Bore share at which cleansing is due; accumulation projects the
# months until a pipe reaches it at its measured rate.
ACTION_BORE_PCT = 30.0


def accumulation(store: Store, catchment_code: str, as_of: str | None = None) -> Row:
    """Per-pipe accumulation rate between the two latest surveys.

    Rate is the depth change over the elapsed years (365.25-day
    year); a falling depth is reported as measured, never floored
    at zero, so a cleansed pipe shows a negative rate. Pipes with
    fewer than two surveys are partial, not zero-rate.
    """
    reference = specs.as_of_day(as_of)
    catchment = network.get_catchment(store, catchment_code)
    by_pipe = sediment_surveys.surveys_by_pipe(store, str(catchment["code"]), reference.isoformat())
    entries = []
    for pipe_code in sorted(by_pipe):
        own = by_pipe[pipe_code]
        latest = own[-1]
        entry: Row = {
            "pipe_code": pipe_code,
            "diameter_mm": latest["diameter_mm"],
            "surveys": len(own),
            "latest_on": latest["surveyed_on"],
            "latest_depth_mm": latest["depth_mm"],
            "band": latest["band"],
            "depth_pct_of_diameter": latest["depth_pct_of_diameter"],
            "rate_mm_per_year": None,
            "rate_pct_per_year": None,
            "months_to_action": None,
            "partial": len(own) < 2,
        }
        if len(own) >= 2:
            prior = own[-2]
            days = (
                specs.parse_date(str(latest["surveyed_on"]), "surveyed_on")
                - specs.parse_date(str(prior["surveyed_on"]), "surveyed_on")
            ).days
            if days > 0:
                rate = (float(latest["depth_mm"]) - float(prior["depth_mm"])) * 365.25 / days
                entry["rate_mm_per_year"] = round(rate, 3)
                entry["rate_pct_per_year"] = round(100.0 * rate / float(latest["diameter_mm"]), 3)
                entry["partial"] = False
                if rate > 0 and float(latest["depth_pct_of_diameter"]) < ACTION_BORE_PCT:
                    gap_mm = ACTION_BORE_PCT / 100.0 * float(latest["diameter_mm"]) - float(
                        latest["depth_mm"]
                    )
                    entry["months_to_action"] = round(12.0 * gap_mm / rate, 1)
                elif float(latest["depth_pct_of_diameter"]) >= ACTION_BORE_PCT:
                    entry["months_to_action"] = 0.0
        entries.append(entry)
    rated = [e for e in entries if e["rate_mm_per_year"] is not None]
    return {
        "catchment_code": catchment["code"],
        "as_of": reference.isoformat(),
        "action_bore_pct": ACTION_BORE_PCT,
        "pipes": entries,
        "rated_pipes": len(rated),
        "mean_rate_mm_per_year": ranking.mean(ranking.field_values(rated, "rate_mm_per_year"), 3),
        "partial": not entries or len(rated) < len(entries),
    }


# Cleansing priority weights, summing to 100; stated in payloads.
PRIORITY_WEIGHTS = {"bore_loss": 45.0, "gradient": 20.0, "diameter": 15.0, "blockages": 20.0}
BLOCKAGE_WINDOW_DAYS = 1095
WATCH_SCORE = 60.0


def prioritise(store: Store, catchment_code: str, as_of: str | None = None) -> Row:
    """Rank surveyed pipes for cleansing by the stated weights.

    Bore loss earns 45 at half the bore lost, gradient 20 on a
    flat or adverse fall falling to 0 at 2%, diameter 15 at
    225 mm or below falling to 0 at 900 mm, and blockage history
    20 at four blockage overflows at either end manhole in the
    1095 days before ``as_of``. Unsurveyed in-service pipes are
    named and make the answer partial; they are never scored as
    clean by default.
    """
    reference = specs.as_of_day(as_of)
    catchment = network.get_catchment(store, catchment_code)
    pipes = store.query_all(
        "SELECT p.*, up.invert_level_m AS upstream_invert_m,"
        " down.invert_level_m AS downstream_invert_m FROM pipe_segments p"
        " JOIN manholes up ON up.code = p.upstream_manhole_code"
        " JOIN manholes down ON down.code = p.downstream_manhole_code"
        " WHERE p.catchment_code = ? AND p.status = 'in_service' ORDER BY p.code",
        (catchment["code"],),
    )
    since = specs.days_before(reference, BLOCKAGE_WINDOW_DAYS)
    blockage_rows = store.query_all(
        "SELECT manhole_code, COUNT(*) AS n FROM overflow_events"
        " WHERE catchment_code = ? AND cause = 'blockage' AND manhole_code IS NOT NULL"
        " AND date(started_at) BETWEEN ? AND ? GROUP BY manhole_code",
        (catchment["code"], since, reference.isoformat()),
    )
    blockages = {str(r["manhole_code"]): int(r["n"]) for r in blockage_rows}
    by_pipe = sediment_surveys.surveys_by_pipe(store, str(catchment["code"]), reference.isoformat())
    entries = []
    unsurveyed = []
    for pipe in pipes:
        own = by_pipe.get(str(pipe["code"]))
        if not own:
            unsurveyed.append(pipe["code"])
            continue
        latest = own[-1]
        depth_pct = float(latest["depth_pct_of_diameter"])
        gradient = round(
            100.0
            * (float(pipe["upstream_invert_m"]) - float(pipe["downstream_invert_m"]))
            / float(pipe["length_m"]),
            3,
        )
        diameter = int(pipe["diameter_mm"])
        count = blockages.get(str(pipe["upstream_manhole_code"]), 0) + blockages.get(
            str(pipe["downstream_manhole_code"]), 0
        )
        components = {
            "bore_loss": round(min(depth_pct, 50.0) / 50.0 * PRIORITY_WEIGHTS["bore_loss"], 2),
            "gradient": round(max(0.0, 1.0 - gradient / 2.0) * PRIORITY_WEIGHTS["gradient"], 2)
            if gradient > 0
            else PRIORITY_WEIGHTS["gradient"],
            "diameter": round(
                min(1.0, max(0.0, (900 - diameter) / 675.0)) * PRIORITY_WEIGHTS["diameter"], 2
            ),
            "blockages": round(min(count, 4) / 4.0 * PRIORITY_WEIGHTS["blockages"], 2),
        }
        score = round(sum(components.values()), 2)
        entries.append(
            {
                "pipe_code": pipe["code"],
                "diameter_mm": diameter,
                "length_m": pipe["length_m"],
                "gradient_pct": gradient,
                "flat": gradient < network_assets.MIN_GRADIENT_PCT,
                "latest_on": latest["surveyed_on"],
                "depth_pct_of_diameter": depth_pct,
                "band": latest["band"],
                "blockages_1095d": count,
                "components": components,
                "priority_score": score,
                "priority_band": flushing_programme.risk_band(score),
            }
        )
    entries.sort(key=lambda e: (-float(e["priority_score"]), str(e["pipe_code"])))
    return {
        "catchment_code": catchment["code"],
        "as_of": reference.isoformat(),
        "weights": PRIORITY_WEIGHTS,
        "blockage_window_days": BLOCKAGE_WINDOW_DAYS,
        "pipes": entries,
        "unsurveyed_pipes": unsurveyed,
        "watch_pipes": [
            e["pipe_code"] for e in entries if float(e["priority_score"]) >= WATCH_SCORE
        ],
        "partial": not entries or bool(unsurveyed),
    }
