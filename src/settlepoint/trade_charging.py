"""Trade-effluent charging depth: strength sampling campaigns.

A Mogden charge is only as defensible as the strength sampling
behind it, so each consent period can carry a planned campaign:
how many samples were promised, of what kind, and which were
actually taken. Composite and flow-proportional samples must
state their aliquots and compositing window; a grab is one
aliquot at one moment. Rejected samples stay on record but do
not count toward the plan. Adjustment notes and reconciliations
live in ``trade_adjustments``; strength profiles and the charging
summary in ``trade_charging_strength``; forecasts and league tables
in ``trade_charging_reports``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor
from settlepoint.trade import get_consent

Row = dict[str, Any]
SAMPLE_KINDS = ("grab", "composite", "flow_proportional")
CAMPAIGN_STATUSES = specs.CAMPAIGN_STATUSES
CAMPAIGN_TRANSITIONS = specs.CAMPAIGN_TRANSITIONS
SAMPLE_STATUSES = ("taken", "rejected")


def _taken_count(store: Store, campaign_code: str) -> int:
    row = store.query_one_required(
        "SELECT COUNT(*) AS n FROM charge_strength_samples"
        " WHERE campaign_code = ? AND status = 'taken'",
        (campaign_code,),
    )
    return int(row["n"])


def create_campaign(
    store: Store,
    actor: str | None,
    code: str,
    consent_code: str,
    campaign_period_start: str,
    campaign_period_end: str,
    campaign_planned_samples: int,
    campaign_sample_kind: str = "composite",
) -> Row:
    """Plan strength sampling for one consent period."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    start, end = specs.require_date_range(campaign_period_start, campaign_period_end)
    planned = specs.require_whole(campaign_planned_samples, "planned_samples", 1, 366)
    kind = specs.require_choice(campaign_sample_kind, SAMPLE_KINDS, "sample_kind")
    with store.transaction():
        consent = get_consent(store, consent_code)
        if start < str(consent["issued_on"]) or end > str(consent["expires_on"]):
            raise invalid("period", "campaign period must lie inside the consent term")
        if store.exists("charge_sampling_campaigns", code):
            raise duplicate("sampling campaign", code)
        clash = store.query_one(
            "SELECT code FROM charge_sampling_campaigns WHERE consent_code = ?"
            " AND period_start = ? AND period_end = ? AND sample_kind = ?",
            (consent["code"], start, end, kind),
        )
        if clash is not None:
            raise duplicate("sampling campaign period", str(clash["code"]))
        store.execute(
            "INSERT INTO charge_sampling_campaigns (code, consent_code, period_start,"
            " period_end, planned_samples, sample_kind, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'planned', ?)",
            (
                code,
                consent["code"],
                start,
                end,
                planned,
                kind,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "campaign_create",
            "trade_consent",
            str(consent["code"]),
            f"{code} planned={planned} kind={kind}",
        )
    return get_campaign(store, code)


def get_campaign(store: Store, code: str) -> Row:
    row = store.fetch_code("charge_sampling_campaigns", "sampling campaign", code)
    row["taken_samples"] = _taken_count(store, str(row["code"]))
    row["missing_samples"] = max(0, int(row["planned_samples"]) - row["taken_samples"])
    return row


def list_campaigns(
    store: Store, consent_code: str | None = None, status: str | None = None
) -> list[Row]:
    consent = specs.optional_code(consent_code, "consent")
    status = specs.optional_choice(status, CAMPAIGN_STATUSES, "status")
    rows = store.query_all(
        "SELECT c.*, COUNT(s.code) AS taken_samples"
        " FROM charge_sampling_campaigns c"
        " LEFT JOIN charge_strength_samples s ON s.campaign_code = c.code"
        "   AND s.status = 'taken'"
        " WHERE (? IS NULL OR c.consent_code = ?) AND (? IS NULL OR c.status = ?)"
        " GROUP BY c.code ORDER BY c.period_start, c.code",
        (consent, consent, status, status),
    )
    for row in rows:
        row["missing_samples"] = max(0, int(row["planned_samples"]) - int(row["taken_samples"]))
    return rows


def set_campaign_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a campaign on; completing short of plan is refused."""
    actor = require_actor(actor)
    status = specs.require_choice(status, CAMPAIGN_STATUSES, "status")
    with store.transaction():
        campaign = get_campaign(store, code)
        specs.require_transition(
            "sampling campaign", CAMPAIGN_TRANSITIONS, str(campaign["status"]), status
        )
        if status == "complete" and int(campaign["missing_samples"]) > 0:
            raise invalid(
                "status", f"campaign is {campaign['missing_samples']} samples short of plan"
            )
        store.execute(
            "UPDATE charge_sampling_campaigns SET status = ? WHERE code = ?",
            (status, campaign["code"]),
        )
        store.audit(
            actor,
            "campaign_status",
            "trade_consent",
            str(campaign["consent_code"]),
            f"{campaign['code']} {campaign['status']}->{status}",
        )
    return get_campaign(store, code)


def record_sample(
    store: Store,
    actor: str | None,
    code: str,
    campaign_code: str,
    sample_sampled_on: str,
    sample_aliquots: int = 1,
    sample_composite_hours: float = 0.0,
    sample_bod_mg_l: float | None = None,
    sample_ss_mg_l: float | None = None,
) -> Row:
    """Record one taken sample under an active campaign.

    Composite kinds must actually composite: at least two aliquots
    over a stated window. A grab claiming either is a data-entry
    error, refused rather than normalised away.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(sample_sampled_on, "sampled_on")
    aliquots = specs.require_whole(sample_aliquots, "aliquots", 1, 1000)
    hours = specs.require_non_negative(sample_composite_hours, "composite_hours")
    if hours > 168:
        raise invalid("composite_hours", "must not exceed 168")
    bod = specs.optional_non_negative({"bod_mg_l": sample_bod_mg_l})["bod_mg_l"]
    ss = specs.optional_non_negative({"ss_mg_l": sample_ss_mg_l})["ss_mg_l"]
    if bod is None and ss is None:
        raise invalid("strength", "at least one of bod_mg_l and ss_mg_l is required")
    with store.transaction():
        campaign = get_campaign(store, campaign_code)
        if campaign["status"] != "active":
            raise invalid("campaign", f"campaign is {campaign['status']}, not active")
        if not str(campaign["period_start"]) <= day.isoformat() <= str(campaign["period_end"]):
            raise invalid("sampled_on", "outside the campaign period")
        if campaign["sample_kind"] == "grab":
            if aliquots != 1 or hours != 0:
                raise invalid("aliquots", "a grab sample is one aliquot with no window")
        elif aliquots < 2 or hours <= 0:
            raise invalid("aliquots", "a composite sample needs 2+ aliquots over a window")
        if store.exists("charge_strength_samples", code):
            raise duplicate("strength sample", code)
        store.execute(
            "INSERT INTO charge_strength_samples (code, campaign_code, sampled_on,"
            " aliquots, composite_hours, bod_mg_l, ss_mg_l, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'taken', ?)",
            (
                code,
                campaign["code"],
                day.isoformat(),
                aliquots,
                hours,
                bod,
                ss,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "campaign_sample",
            "trade_consent",
            str(campaign["consent_code"]),
            f"{campaign['code']}/{code} bod={bod} ss={ss}",
        )
    return get_sample(store, code)


def get_sample(store: Store, code: str) -> Row:
    return store.fetch_code("charge_strength_samples", "strength sample", code)


def list_samples(store: Store, campaign_code: str, status: str | None = None) -> list[Row]:
    campaign = get_campaign(store, campaign_code)
    status = specs.optional_choice(status, SAMPLE_STATUSES, "status")
    return store.query_all(
        "SELECT * FROM charge_strength_samples WHERE campaign_code = ?"
        " AND (? IS NULL OR status = ?) ORDER BY sampled_on, code",
        (campaign["code"], status, status),
    )


def set_sample_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Reject a taken sample (broken bottle, lab failure); no un-reject."""
    actor = require_actor(actor)
    status = specs.require_choice(status, SAMPLE_STATUSES, "status")
    with store.transaction():
        sample = get_sample(store, code)
        specs.require_transition(
            "strength sample",
            {"taken": ("rejected",), "rejected": ()},
            str(sample["status"]),
            status,
        )
        campaign = get_campaign(store, str(sample["campaign_code"]))
        if campaign["status"] == "complete":
            raise invalid("campaign", "a completed campaign's samples are frozen")
        store.execute(
            "UPDATE charge_strength_samples SET status = ? WHERE code = ?", (status, sample["code"])
        )
        store.audit(
            actor,
            "campaign_sample_status",
            "trade_consent",
            str(campaign["consent_code"]),
            f"{sample['code']} {sample['status']}->{status}",
        )
    return get_sample(store, code)


def campaign_progress(store: Store, code: str) -> Row:
    """Planned versus taken, with aliquot-weighted mean strength."""
    campaign = get_campaign(store, code)
    stats = store.query_one_required(
        "SELECT COUNT(*) AS taken,"
        " SUM(CASE WHEN status = 'rejected' THEN 1 ELSE 0 END) AS rejected,"
        " SUM(CASE WHEN status = 'taken' AND bod_mg_l IS NOT NULL"
        "      THEN bod_mg_l * aliquots END) AS bod_weighted,"
        " SUM(CASE WHEN status = 'taken' AND bod_mg_l IS NOT NULL"
        "      THEN aliquots END) AS bod_aliquots,"
        " SUM(CASE WHEN status = 'taken' AND ss_mg_l IS NOT NULL"
        "      THEN ss_mg_l * aliquots END) AS ss_weighted,"
        " SUM(CASE WHEN status = 'taken' AND ss_mg_l IS NOT NULL"
        "      THEN aliquots END) AS ss_aliquots,"
        " MAX(CASE WHEN status = 'taken' THEN sampled_on END) AS latest_sampled_on"
        " FROM charge_strength_samples WHERE campaign_code = ?",
        (campaign["code"],),
    )
    planned = int(campaign["planned_samples"])
    taken = int(campaign["taken_samples"])

    def weighted(total: object, weight: object) -> float | None:
        if total is None or not weight:
            return None
        return round(float(total) / float(weight), 3)  # type: ignore[arg-type]

    return {
        **campaign,
        "rejected_samples": int(stats["rejected"] or 0),
        "coverage_pct": round(100.0 * taken / planned, 2),
        "extra_samples": max(0, taken - planned),
        "mean_bod_mg_l": weighted(stats["bod_weighted"], stats["bod_aliquots"]),
        "mean_ss_mg_l": weighted(stats["ss_weighted"], stats["ss_aliquots"]),
        "latest_sampled_on": stats["latest_sampled_on"],
        "plan_met": taken >= planned,
        "partial": taken < planned,
    }
