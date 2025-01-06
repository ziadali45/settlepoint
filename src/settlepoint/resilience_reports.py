"""Resilience reporting: summary, trend and plant ranking.

Residual risk compounds implemented adaptation options
multiplicatively per assessment: two options cutting risk by 50%
and 20% leave 40% of the original score, never below zero.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import plants, ranking, resilience, specs
from settlepoint.store import Store

Row = dict[str, Any]


def _residuals(store: Store, plant_code: str) -> dict[str, float]:
    """Residual score per current assessment after implemented options."""
    rows = store.query_all(
        "SELECT a.code AS assessment_code, a.risk_score AS score,"
        " o.risk_reduction_pct AS reduction"
        " FROM resilience_assessments a"
        " LEFT JOIN adaptation_options o ON o.assessment_code = a.code"
        " AND o.status = 'implemented'"
        " WHERE a.plant_code = ? AND a.status = 'current' ORDER BY a.code",
        (plant_code,),
    )
    factors: dict[str, Decimal] = {}
    scores: dict[str, int] = {}
    for row in rows:
        code = str(row["assessment_code"])
        scores[code] = int(row["score"])
        factor = factors.setdefault(code, Decimal(1))
        if row["reduction"] is not None:
            factors[code] = factor * (Decimal(100) - Decimal(str(row["reduction"]))) / Decimal(100)
    return {
        code: float(
            (Decimal(scores[code]) * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        for code, factor in factors.items()
    }


def resilience_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Current risk, exposure, adaptation spend and overdue actions."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    code = str(plant["code"])
    assessed = store.query_one_required(
        "SELECT COUNT(*) AS current_assessments,"
        " COALESCE(AVG(risk_score), 0) AS avg_score,"
        " COALESCE(MAX(risk_score), 0) AS max_score,"
        " COALESCE(SUM(risk_band = 'extreme'), 0) AS extreme,"
        " COALESCE(SUM(risk_band = 'high'), 0) AS high,"
        " COALESCE(SUM(asset_code IS NOT NULL), 0) AS asset_assessments"
        " FROM resilience_assessments WHERE plant_code = ? AND status = 'current'",
        (code,),
    )
    period = store.query_one_required(
        "SELECT COUNT(*) AS assessments_in_period FROM resilience_assessments"
        " WHERE plant_code = ? AND assessed_on BETWEEN ? AND ?",
        (code, start, end),
    )
    hazards = store.query_all(
        "SELECT hazard, MAX(exposure_level) AS max_level, COUNT(*) AS exposures"
        " FROM climate_exposures WHERE plant_code = ? GROUP BY hazard ORDER BY hazard",
        (code,),
    )
    options = store.query_one_required(
        "SELECT COUNT(*) AS options,"
        " COALESCE(SUM(status = 'implemented'), 0) AS implemented,"
        " COALESCE(SUM(CASE WHEN status = 'implemented' THEN cost_cents ELSE 0 END), 0)"
        "  AS implemented_cost_cents,"
        " COALESCE(SUM(CASE WHEN status IN ('approved', 'funded') THEN cost_cents ELSE 0 END), 0)"
        "  AS pipeline_cost_cents"
        " FROM adaptation_options WHERE plant_code = ?",
        (code,),
    )
    actions = store.query_one_required(
        "SELECT COUNT(*) AS actions,"
        " COALESCE(SUM(a.status IN ('pending', 'in_progress') AND a.due_on < ?), 0)"
        "  AS overdue_actions,"
        " COALESCE(SUM(a.status = 'done'), 0) AS done_actions"
        " FROM resilience_plan_actions a JOIN resilience_plans p ON p.code = a.plan_code"
        " WHERE p.plant_code = ? AND p.status IN ('draft', 'active')",
        (end, code),
    )
    residuals = _residuals(store, code)
    current = int(assessed["current_assessments"])
    avg_residual = round(sum(residuals.values()) / len(residuals), 2) if residuals else None
    top = [
        {
            "code": item["code"],
            "asset_code": item["asset_code"],
            "risk_score": item["risk_score"],
            "risk_band": item["risk_band"],
            "residual_score": residuals.get(str(item["code"])),
        }
        for item in resilience.list_assessments(store, code, status="current")[:5]
    ]
    implemented_cost = int(options["implemented_cost_cents"])
    return {
        "plant_code": code,
        "since": start,
        "until": end,
        "current_assessments": current,
        "asset_assessments": int(assessed["asset_assessments"]),
        "assessments_in_period": int(period["assessments_in_period"]),
        "avg_risk_score": round(float(assessed["avg_score"]), 2) if current else None,
        "max_risk_score": int(assessed["max_score"]) if current else None,
        "extreme_assessments": int(assessed["extreme"]),
        "high_assessments": int(assessed["high"]),
        "avg_residual_score": avg_residual,
        "hazards": [
            {
                "hazard": row["hazard"],
                "max_level": int(row["max_level"]),
                "level_label": resilience.EXPOSURE_LABELS[int(row["max_level"])],
                "exposures": int(row["exposures"]),
            }
            for row in hazards
        ],
        "options": int(options["options"]),
        "implemented_options": int(options["implemented"]),
        "implemented_cost_cents": implemented_cost,
        "implemented_cost": specs.format_money(implemented_cost),
        "pipeline_cost_cents": int(options["pipeline_cost_cents"]),
        "actions": int(actions["actions"]),
        "done_actions": int(actions["done_actions"]),
        "overdue_actions": int(actions["overdue_actions"]),
        "top_risks": top,
        "partial": current == 0,
    }


def resilience_trend(store: Store, plant_code: str) -> Row:
    """Monthly assessment volume, average score and implementations."""
    plant = plants.get_plant(store, plant_code)
    assessed = store.query_all(
        "SELECT substr(assessed_on, 1, 7) AS month, COUNT(*) AS assessments,"
        " AVG(risk_score) AS avg_score, MAX(risk_score) AS max_score"
        " FROM resilience_assessments WHERE plant_code = ?"
        " GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    implemented = {
        str(row["month"]): int(row["implemented"])
        for row in store.query_all(
            "SELECT substr(implemented_on, 1, 7) AS month, COUNT(*) AS implemented"
            " FROM adaptation_options WHERE plant_code = ? AND implemented_on IS NOT NULL"
            " GROUP BY month",
            (plant["code"],),
        )
    }
    months = [
        {
            "month": row["month"],
            "assessments": int(row["assessments"]),
            "avg_risk_score": round(float(row["avg_score"]), 2),
            "max_risk_score": int(row["max_score"]),
            "implemented_options": implemented.get(str(row["month"]), 0),
        }
        for row in assessed
    ]
    worst = max(months, key=lambda item: float(item["avg_risk_score"]), default=None)
    best = min(months, key=lambda item: float(item["avg_risk_score"]), default=None)
    return {
        "plant_code": plant["code"],
        "months": months,
        "worst_month": worst["month"] if worst else None,
        "best_month": best["month"] if best else None,
        "partial": not months,
    }


def compare_resilience(store: Store, since: str, until: str) -> Row:
    """Rank plants by average residual risk, lowest first."""
    return ranking.compare_plants(
        store,
        since,
        until,
        resilience_summary,
        "avg_residual_score",
        "lowest_residual_risk",
        higher_is_better=False,
    )
