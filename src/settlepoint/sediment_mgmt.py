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

from settlepoint import entities, flushing, network, network_assets, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
CAMPAIGN_METHODS = ("sonar", "cctv", "manual", "profiling")
CAMPAIGN_STATUSES = ("planned", "active", "complete", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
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

    def check(catchment: Row) -> None:
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")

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
        check=check,
    )


def get_campaign(store: Store, code: str) -> Row:
    row = store.query_one(
        _CAMPAIGN_SELECT + " WHERE c.code = ? GROUP BY c.code", (specs.require_code(code),)
    )
    if row is None:
        raise not_found("sediment campaign", specs.require_code(code))
    return _dress_campaign(row)


def list_campaigns(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, CAMPAIGN_STATUSES, "status")
    rows = store.query_all(
        _CAMPAIGN_SELECT
        + " WHERE (? IS NULL OR c.catchment_code = ?) AND (? IS NULL OR c.status = ?)"
        " GROUP BY c.code ORDER BY c.catchment_code, c.starts_on, c.code",
        (catchment, catchment, wanted, wanted),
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


_SURVEY_SELECT = (
    "SELECT s.*, s.depth_mm AS sediment_depth_mm, s.grade AS sediment_grade,"
    " p.diameter_mm, p.length_m, p.catchment_code, c.method AS campaign_method"
    " FROM sediment_surveys s JOIN pipe_segments p ON p.code = s.pipe_code"
    " JOIN sediment_campaigns c ON c.code = s.campaign_code"
)


def _dress_survey(row: Row) -> Row:
    return {**row, **flushing.sediment_verdict(row)}


def list_surveys(
    store: Store,
    campaign_code: str | None = None,
    catchment_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    campaign = specs.optional_code(campaign_code, "campaign")
    catchment = specs.optional_code(catchment_code, "catchment")
    rows = store.query_all(
        _SURVEY_SELECT + " WHERE (? IS NULL OR s.campaign_code = ?)"
        " AND (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR s.surveyed_on >= ?) AND (? IS NULL OR s.surveyed_on <= ?)"
        " ORDER BY s.surveyed_on, s.pipe_code, s.code",
        (campaign, campaign, catchment, catchment, *specs.optional_date_range(since, until)),
    )
    return [_dress_survey(row) for row in rows]


def record_survey(
    store: Store,
    actor: str | None,
    code: str,
    campaign_code: str,
    pipe_code: str,
    surveyed_on: str,
    survey_depth_mm: float,
    survey_grade: int,
    survey_length_m: float,
    *,
    survey_note: str = "",
) -> Row:
    """Record one pipe's sediment depth inside a campaign window."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(surveyed_on, "surveyed_on")
    depth = specs.require_non_negative(survey_depth_mm, "depth_mm")
    grade = specs.require_condition_grade(survey_grade, "grade")
    length = specs.require_positive(survey_length_m, "surveyed_length_m")
    with store.transaction():
        campaign = get_campaign(store, campaign_code)
        if campaign["status"] in ("complete", "cancelled"):
            raise conflict(f"campaign {campaign['code']} is {campaign['status']}")
        if not str(campaign["starts_on"]) <= day.isoformat() <= str(campaign["ends_on"]):
            raise invalid("surveyed_on", "outside the campaign window")
        pipe = network_assets.get_pipe(store, pipe_code)
        if pipe["catchment_code"] != campaign["catchment_code"]:
            raise conflict("pipe belongs to a different catchment than the campaign")
        if depth > float(pipe["diameter_mm"]):
            raise invalid("depth_mm", "cannot exceed the pipe diameter")
        if length > float(pipe["length_m"]):
            raise invalid("surveyed_length_m", "cannot exceed the pipe length")
        if store.exists("sediment_surveys", code):
            raise duplicate("sediment survey", code)
        clash = store.query_one(
            "SELECT code FROM sediment_surveys WHERE campaign_code = ? AND pipe_code = ?",
            (campaign["code"], pipe["code"]),
        )
        if clash is not None:
            raise conflict(f"pipe already surveyed in this campaign as {clash['code']}")
        store.insert_row(
            "sediment_surveys",
            {
                "code": code,
                "campaign_code": campaign["code"],
                "pipe_code": pipe["code"],
                "surveyed_on": day.isoformat(),
                "depth_mm": depth,
                "grade": grade,
                "surveyed_length_m": length,
                "note": specs.optional_text(survey_note, "note"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "survey", "sediment_campaign", str(campaign["code"]), str(pipe["code"]))
    return next(s for s in list_surveys(store, str(campaign["code"])) if s["code"] == code)


# Bore share at which cleansing is due; accumulation projects the
# months until a pipe reaches it at its measured rate.
ACTION_BORE_PCT = 30.0


def _surveys_by_pipe(store: Store, catchment_code: str, as_of: str) -> dict[str, list[Row]]:
    by_pipe: dict[str, list[Row]] = {}
    for survey in list_surveys(store, None, catchment_code):
        if str(survey["surveyed_on"]) <= as_of:
            by_pipe.setdefault(str(survey["pipe_code"]), []).append(survey)
    return by_pipe


def accumulation(store: Store, catchment_code: str, as_of: str | None = None) -> Row:
    """Per-pipe accumulation rate between the two latest surveys.

    Rate is the depth change over the elapsed years (365.25-day
    year); a falling depth is reported as measured, never floored
    at zero, so a cleansed pipe shows a negative rate. Pipes with
    fewer than two surveys are partial, not zero-rate.
    """
    reference = specs.as_of_day(as_of)
    catchment = network.get_catchment(store, catchment_code)
    by_pipe = _surveys_by_pipe(store, str(catchment["code"]), reference.isoformat())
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
