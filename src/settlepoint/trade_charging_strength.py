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
