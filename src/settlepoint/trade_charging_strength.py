"""Strength evidence and charging health for trade-effluent charging.

A Mogden charge is only as defensible as the strength sampling
behind it: ``strength_profile`` gathers every piece of strength
evidence for one consent period, and ``charging_summary`` rolls
charges, adjustments, campaigns and reconciliations up for a plant
(or all plants) over a period. Campaign and sample records live in
``trade_charging``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.store import Store
from settlepoint.trade import get_consent

Row = dict[str, Any]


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


def _plant_period(alias: str) -> str:
    """Optional-plant plus period filter for a summary query.

    ``alias`` is a module literal naming the period-bearing table;
    filter values stay bound parameters.
    """
    return (
        " WHERE (? IS NULL OR c.plant_code = ?)"
        f" AND {alias}.period_start >= ? AND {alias}.period_end <= ?"
    )


def charging_summary(
    store: Store, plant_code: str | None, period_start: str, period_end: str
) -> Row:
    """Charging health for a plant (or all plants) over a period."""
    plant = specs.optional_code(plant_code, "plant")
    start, end = specs.require_date_range(period_start, period_end)
    params = (plant, plant, start, end)
    charges = store.query_all(
        "SELECT ch.status, COUNT(*) AS charges, SUM(ch.total_cents) AS total_cents,"
        " SUM(ch.surcharge_cents) AS surcharge_cents, SUM(ch.volume_m3) AS volume_m3"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        + _plant_period("ch")
        + " GROUP BY ch.status ORDER BY ch.status",
        params,
    )
    adjustments = store.query_all(
        "SELECT a.status, a.kind, COUNT(*) AS notes, SUM(a.amount_cents) AS amount_cents"
        " FROM charge_adjustments a"
        " JOIN consent_charges ch ON ch.code = a.charge_code"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        + _plant_period("ch")
        + " GROUP BY a.status, a.kind ORDER BY a.status, a.kind",
        params,
    )
    campaigns = store.query_one_required(
        "SELECT COUNT(DISTINCT camp.code) AS campaigns,"
        " COUNT(s.code) AS taken_samples,"
        " (SELECT COALESCE(SUM(planned_samples), 0) FROM charge_sampling_campaigns"
        "   WHERE code IN (SELECT camp2.code FROM charge_sampling_campaigns camp2"
        "     JOIN trade_consents c2 ON c2.code = camp2.consent_code"
        "     WHERE (? IS NULL OR c2.plant_code = ?)"
        "       AND camp2.period_start >= ? AND camp2.period_end <= ?"
        "       AND camp2.status != 'cancelled')) AS planned_samples"
        " FROM charge_sampling_campaigns camp"
        " JOIN trade_consents c ON c.code = camp.consent_code"
        " LEFT JOIN charge_strength_samples s ON s.campaign_code = camp.code"
        "   AND s.status = 'taken'" + _plant_period("camp") + " AND camp.status != 'cancelled'",
        (*params, *params),
    )
    reconciliations = store.query_one_required(
        "SELECT COUNT(*) AS reconciliations,"
        " COALESCE(SUM(r.variance_cents), 0) AS variance_cents,"
        " SUM(CASE WHEN r.status = 'disputed' THEN 1 ELSE 0 END) AS disputed"
        " FROM charge_reconciliations r"
        " JOIN trade_consents c ON c.code = r.consent_code" + _plant_period("r"),
        params,
    )
    missing = max(0, int(campaigns["planned_samples"]) - int(campaigns["taken_samples"]))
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
        "planned_samples": int(campaigns["planned_samples"]),
        "taken_samples": int(campaigns["taken_samples"]),
        "missing_samples": missing,
        "reconciliations": int(reconciliations["reconciliations"]),
        "reconciliation_variance_cents": int(reconciliations["variance_cents"]),
        "disputed_reconciliations": int(reconciliations["disputed"] or 0),
        "partial": missing > 0 or int(reconciliations["disputed"] or 0) > 0,
    }
