"""Trade-effluent discharger risk scoring.

Consents, discharges and sampled results stay in ``trade`` (and
charging in ``charging``, grease traps in ``fog``); this module
scores how much attention one consent deserves. Each assessment
looks back 365 days from its date and combines four weighted
components into a 0-100 score:

- load variability (25): ``25 * min(cv, 1)`` where ``cv`` is the
  coefficient of variation (population stdev / mean) of daily
  discharge flow in the window; fewer than two discharge days
  gives cv 0 and the assessment is flagged partial.
- toxic/inhibitory substances (25): ``min(25, 5 * toxic +
  10 * inhibitory)`` substance counts declared by the assessor,
  inhibitory substances weighing double because they can upset
  the biology, not just pass through.
- compliance history (30): ``min(30, 6 * breaches)`` where a
  breach is a flow day over the consent maximum or a sampled
  result over its consent limit, both counted from ``trade``
  records in the window.
- spill history (20): ``min(20, 5 * spills + min(10, volume))``
  for spills in the last 12 months, volume in cubic metres.

Bands set the inspection interval: low (<25) yearly, moderate
(<50) half-yearly, high (<75) quarterly, critical (>=75)
monthly. Component scores are stored with the assessment so a
score can always be explained after the underlying records age.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from settlepoint import entities, specs
from settlepoint.store import Store

Row = dict[str, Any]
BANDS = ("low", "moderate", "high", "critical")
INSPECTION_OUTCOMES = ("satisfactory", "advisory", "enforcement")
WEIGHTS = {"variability": 25.0, "substances": 25.0, "compliance": 30.0, "spills": 20.0}
ASSESSMENT_REGISTRY = entities.Registry(
    "trade_risk_assessments", "trade risk assessment", "trade_risk_assessment"
)
INSPECTION_REGISTRY = entities.Registry(
    "trade_risk_inspections", "trade risk inspection", "trade_risk_inspection"
)


def band_for(score: float) -> tuple[str, int]:
    """Risk band and inspection interval in days for a total score."""
    if score < 25.0:
        return "low", 365
    if score < 50.0:
        return "moderate", 180
    if score < 75.0:
        return "high", 90
    return "critical", 30


def component_scores(
    cv: float, toxic: int, inhibitory: int, breaches: int, spills: int, spill_volume_m3: float
) -> dict[str, float]:
    """The four weighted components; see the module docstring."""
    return {
        "variability_score": round(WEIGHTS["variability"] * min(cv, 1.0), 2),
        "substance_score": round(min(25.0, 5.0 * toxic + 10.0 * inhibitory), 2),
        "compliance_score": round(min(30.0, 6.0 * breaches), 2),
        "spill_score": round(min(20.0, 5.0 * spills + min(10.0, spill_volume_m3)), 2),
    }


def _window_stats(store: Store, consent: Row, assessed_on: str) -> Row:
    """Discharge variability and breach counts for the lookback."""
    start = (specs.parse_date(assessed_on, "assessed_on") - timedelta(days=364)).isoformat()
    flows = store.query_all(
        "SELECT flow_m3 FROM consent_discharges WHERE consent_code = ?"
        " AND discharge_date BETWEEN ? AND ? ORDER BY discharge_date",
        (consent["code"], start, assessed_on),
    )
    values = [float(row["flow_m3"]) for row in flows]
    mean = sum(values) / len(values) if values else 0.0
    if len(values) >= 2 and mean > 0:
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        cv = math.sqrt(variance) / mean
    else:
        cv = 0.0
    window = (consent["code"], start, assessed_on)
    breaches = store.query_one_required(
        "SELECT"
        " (SELECT COUNT(*) FROM consent_discharges d WHERE d.consent_code = ?"
        "  AND d.discharge_date BETWEEN ? AND ? AND d.flow_m3 > ?) AS flow_breaches,"
        " (SELECT COUNT(*) FROM consent_results r"
        "  JOIN consent_limits l ON l.consent_code = r.consent_code"
        "  AND l.parameter = r.parameter AND l.unit = r.unit"
        "  WHERE r.consent_code = ? AND r.discharge_date BETWEEN ? AND ?"
        "  AND r.value > l.limit_value) AS result_breaches,"
        " (SELECT COUNT(*) FROM consent_results r"
        "  JOIN consent_limits l ON l.consent_code = r.consent_code"
        "  AND l.parameter = r.parameter AND l.unit = r.unit"
        "  WHERE r.consent_code = ? AND r.discharge_date BETWEEN ? AND ?)"
        "  AS assessed_results",
        (*window, float(consent["max_daily_flow_m3"]), *window, *window),
    )
    return {
        "window_start": start,
        "discharge_days": len(values),
        "load_variability_cv": round(cv, 4),
        "mean_utilisation_pct": (
            round(100.0 * mean / float(consent["max_daily_flow_m3"]), 2) if values else 0.0
        ),
        "flow_breaches": int(breaches["flow_breaches"]),
        "result_breaches": int(breaches["result_breaches"]),
        "assessed_results": int(breaches["assessed_results"]),
    }
