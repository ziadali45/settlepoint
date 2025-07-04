"""Trade-effluent charging depth: strength sampling campaigns.

A Mogden charge is only as defensible as the strength sampling
behind it, so each consent period can carry a planned campaign:
how many samples were promised, of what kind, and which were
actually taken. Composite and flow-proportional samples must
state their aliquots and compositing window; a grab is one
aliquot at one moment. Rejected samples stay on record but do
not count toward the plan. Adjustment notes and reconciliations
live in ``trade_adjustments``; forecasts and league tables in
``trade_charging_reports``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor
from settlepoint.trade import get_consent

Row = dict[str, Any]
SAMPLE_KINDS = ("grab", "composite", "flow_proportional")
CAMPAIGN_STATUSES = ("planned", "active", "complete", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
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


def strength_profile(store: Store, consent_code: str, period_start: str, period_end: str) -> Row:
    """All strength evidence for a consent period, both sources.

    Campaign samples and discharge-day results are reported side
    by side rather than merged: they are sampled differently, and
    a charge challenge turns on exactly that difference.
    """
    consent = get_consent(store, consent_code)
    start, end = specs.require_date_range(period_start, period_end)
    campaign = store.query_one_required(
        "SELECT COUNT(DISTINCT c.code) AS campaigns, COUNT(s.code) AS samples,"
        " AVG(s.bod_mg_l) AS mean_bod_mg_l, AVG(s.ss_mg_l) AS mean_ss_mg_l,"
        " MAX(s.sampled_on) AS latest_sampled_on"
        " FROM charge_sampling_campaigns c"
        " LEFT JOIN charge_strength_samples s ON s.campaign_code = c.code"
        "   AND s.status = 'taken' AND s.sampled_on BETWEEN ? AND ?"
        " WHERE c.consent_code = ? AND c.period_start <= ? AND c.period_end >= ?",
        (start, end, consent["code"], end, start),
    )
    results = store.query_all(
        "SELECT parameter, COUNT(*) AS samples, AVG(value) AS mean_value,"
        " MAX(discharge_date) AS latest_on FROM consent_results"
        " WHERE consent_code = ? AND parameter IN ('bod5', 'tss')"
        "   AND discharge_date BETWEEN ? AND ? GROUP BY parameter",
        (consent["code"], start, end),
    )
    by_parameter = {str(row["parameter"]): row for row in results}
    bod = by_parameter.get("bod5", {})
    ss = by_parameter.get("tss", {})
    latest = max(
        [
            str(value)
            for value in (campaign["latest_sampled_on"], bod.get("latest_on"), ss.get("latest_on"))
            if value
        ],
        default=None,
    )
    return {
        "consent_code": consent["code"],
        "customer_code": consent["customer_code"],
        "period_start": start,
        "period_end": end,
        "campaigns": int(campaign["campaigns"]),
        "campaign_samples": int(campaign["samples"]),
        "campaign_mean_bod_mg_l": _rounded(campaign["mean_bod_mg_l"]),
        "campaign_mean_ss_mg_l": _rounded(campaign["mean_ss_mg_l"]),
        "result_bod_samples": int(bod.get("samples", 0)),
        "result_mean_bod_mg_l": _rounded(bod.get("mean_value")),
        "result_ss_samples": int(ss.get("samples", 0)),
        "result_mean_ss_mg_l": _rounded(ss.get("mean_value")),
        "latest_strength_on": latest,
        "partial": latest is None or not bod or not ss,
    }


def _rounded(value: object) -> float | None:
    return None if value is None else round(float(value), 3)  # type: ignore[arg-type]


def charging_summary(
    store: Store, plant_code: str | None, period_start: str, period_end: str
) -> Row:
    """Charging health for a plant (or all plants) over a period."""
    plant = specs.optional_code(plant_code, "plant")
    start, end = specs.require_date_range(period_start, period_end)
    charges = store.query_all(
        "SELECT ch.status, COUNT(*) AS charges, SUM(ch.total_cents) AS total_cents,"
        " SUM(ch.surcharge_cents) AS surcharge_cents, SUM(ch.volume_m3) AS volume_m3"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        "   AND ch.period_start >= ? AND ch.period_end <= ?"
        " GROUP BY ch.status ORDER BY ch.status",
        (plant, plant, start, end),
    )
    adjustments = store.query_all(
        "SELECT a.status, a.kind, COUNT(*) AS notes, SUM(a.amount_cents) AS amount_cents"
        " FROM charge_adjustments a"
        " JOIN consent_charges ch ON ch.code = a.charge_code"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        "   AND ch.period_start >= ? AND ch.period_end <= ?"
        " GROUP BY a.status, a.kind ORDER BY a.status, a.kind",
        (plant, plant, start, end),
    )
    campaigns = store.query_one_required(
        "SELECT COUNT(DISTINCT camp.code) AS campaigns,"
        " COUNT(s.code) AS taken_samples"
        " FROM charge_sampling_campaigns camp"
        " JOIN trade_consents c ON c.code = camp.consent_code"
        " LEFT JOIN charge_strength_samples s ON s.campaign_code = camp.code"
        "   AND s.status = 'taken'"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        "   AND camp.period_start >= ? AND camp.period_end <= ?"
        "   AND camp.status != 'cancelled'",
        (plant, plant, start, end),
    )
    reconciliations = store.query_one_required(
        "SELECT COUNT(*) AS reconciliations,"
        " COALESCE(SUM(r.variance_cents), 0) AS variance_cents,"
        " SUM(CASE WHEN r.status = 'disputed' THEN 1 ELSE 0 END) AS disputed"
        " FROM charge_reconciliations r"
        " JOIN trade_consents c ON c.code = r.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        "   AND r.period_start >= ? AND r.period_end <= ?",
        (plant, plant, start, end),
    )
    # SUM over the campaign join would multiply planned_samples by
    # samples taken; recompute planned on campaigns alone.
    planned = store.query_one_required(
        "SELECT COALESCE(SUM(camp.planned_samples), 0) AS planned_samples"
        " FROM charge_sampling_campaigns camp"
        " JOIN trade_consents c ON c.code = camp.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        "   AND camp.period_start >= ? AND camp.period_end <= ?"
        "   AND camp.status != 'cancelled'",
        (plant, plant, start, end),
    )
    missing = max(0, int(planned["planned_samples"]) - int(campaigns["taken_samples"]))
    by_status = {str(row["status"]): row for row in charges}
    return {
        "plant_code": plant,
        "period_start": start,
        "period_end": end,
        "charges_by_status": charges,
        "draft_cents": int(by_status.get("draft", {}).get("total_cents", 0) or 0),
        "invoiced_cents": int(by_status.get("invoiced", {}).get("total_cents", 0) or 0),
        "surcharge_cents": sum(int(row["surcharge_cents"] or 0) for row in charges),
        "adjustments": adjustments,
        "campaigns": int(campaigns["campaigns"]),
        "planned_samples": int(planned["planned_samples"]),
        "taken_samples": int(campaigns["taken_samples"]),
        "missing_samples": missing,
        "reconciliations": int(reconciliations["reconciliations"]),
        "reconciliation_variance_cents": int(reconciliations["variance_cents"]),
        "disputed_reconciliations": int(reconciliations["disputed"] or 0),
        "partial": missing > 0 or int(reconciliations["disputed"] or 0) > 0,
    }
