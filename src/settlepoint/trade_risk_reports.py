"""Trade-effluent risk reports: summary, trend, plant comparison."""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.store import Store
from settlepoint.trade_risk import BANDS

Row = dict[str, Any]


def _rounded(value: Any) -> float | None:
    return round(float(value), 2) if value is not None else None


def risk_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Assessment outcomes for one plant over a period."""
    plant = plants.get_plant(store, plant_code)
    window = specs.require_date_range(since, until)
    params = (plant["code"], *window)
    totals = store.query_one_required(
        "SELECT COUNT(*) AS assessments, COUNT(DISTINCT a.consent_code) AS consents,"
        " AVG(a.total_score) AS mean_score, MAX(a.total_score) AS worst_score,"
        " COALESCE(SUM(a.compliance_breaches), 0) AS breaches,"
        " COALESCE(SUM(a.spill_count_12m), 0) AS spills"
        " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE c.plant_code = ? AND a.assessed_on BETWEEN ? AND ?",
        params,
    )
    by_band = store.query_all(
        "SELECT a.band, COUNT(*) AS assessments, AVG(a.total_score) AS mean_score"
        " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE c.plant_code = ? AND a.assessed_on BETWEEN ? AND ? GROUP BY a.band",
        params,
    )
    band_counts = dict.fromkeys(BANDS, 0)
    band_means: dict[str, float | None] = dict.fromkeys(BANDS)
    for row in by_band:
        band_counts[str(row["band"])] = int(row["assessments"])
        band_means[str(row["band"])] = _rounded(row["mean_score"])
    worst = store.query_all(
        "SELECT a.code, a.consent_code, c.customer_code, a.assessed_on, a.total_score, a.band"
        " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE c.plant_code = ? AND a.assessed_on BETWEEN ? AND ?"
        " ORDER BY a.total_score DESC, a.code LIMIT 5",
        params,
    )
    inspections = store.query_one_required(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(i.outcome = 'enforcement'), 0) AS enforcement"
        " FROM trade_risk_inspections i"
        " JOIN trade_risk_assessments a ON a.code = i.assessment_code"
        " JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE c.plant_code = ? AND i.inspected_on BETWEEN ? AND ?",
        params,
    )
    assessments = int(totals["assessments"])
    return {
        "plant_code": plant["code"],
        "since": window[0],
        "until": window[1],
        "assessments": assessments,
        "consents_assessed": int(totals["consents"]),
        "mean_score": _rounded(totals["mean_score"]),
        "worst_score": _rounded(totals["worst_score"]),
        "compliance_breaches": int(totals["breaches"]),
        "spills_reported": int(totals["spills"]),
        "by_band": band_counts,
        "mean_score_by_band": band_means,
        "high_or_critical": band_counts["high"] + band_counts["critical"],
        "worst": worst,
        "inspections": int(inspections["total"]),
        "enforcement_inspections": int(inspections["enforcement"]),
        "partial": assessments == 0,
    }


def risk_trend(store: Store, plant_code: str) -> Row:
    """Monthly mean and worst scores for one plant, oldest first."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(a.assessed_on, 1, 7) AS month, COUNT(*) AS assessments,"
        " AVG(a.total_score) AS mean_score, MAX(a.total_score) AS worst_score,"
        " SUM(a.band IN ('high', 'critical')) AS high_or_critical"
        " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
        " WHERE c.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "assessments": int(row["assessments"]),
            "mean_score": _rounded(row["mean_score"]),
            "worst_score": _rounded(row["worst_score"]),
            "high_or_critical": int(row["high_or_critical"]),
        }
        for row in rows
    ]
    return {"plant_code": plant["code"], "months": months, "partial": not months}


def compare_risk(store: Store, since: str, until: str) -> Row:
    """Rank plants by mean discharger risk over a period."""
    window = specs.require_date_range(since, until)
    rows = store.query_all(
        "SELECT p.code AS plant_code, p.name AS plant_name, COUNT(a.code) AS assessments,"
        " AVG(a.total_score) AS mean_score, MAX(a.total_score) AS worst_score,"
        " COALESCE(SUM(a.band IN ('high', 'critical')), 0) AS high_or_critical"
        " FROM plants p LEFT JOIN trade_consents c ON c.plant_code = p.code"
        " LEFT JOIN trade_risk_assessments a ON a.consent_code = c.code"
        " AND a.assessed_on BETWEEN ? AND ?"
        " GROUP BY p.code ORDER BY mean_score DESC, p.code",
        window,
    )
    ranked = [
        {
            "plant_code": row["plant_code"],
            "plant_name": row["plant_name"],
            "assessments": int(row["assessments"]),
            "mean_score": _rounded(row["mean_score"]),
            "worst_score": _rounded(row["worst_score"]),
            "high_or_critical": int(row["high_or_critical"]),
        }
        for row in rows
    ]
    return {
        "since": window[0],
        "until": window[1],
        "plants": ranked,
        "partial": all(row["assessments"] == 0 for row in ranked),
    }
