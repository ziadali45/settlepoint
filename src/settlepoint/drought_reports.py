"""Drought assessment, water balance and period reports.

Assessment answers the operator's question -- escalate, hold, or
step down, and flush or not -- from the latest observation, the
run of consecutive low days behind it and the recent flow slope.
Water balance compares dry-day flow with the sanitary flow the
catchment population should produce: a persistent excess is
infiltration the drought has not stopped, a persistent deficit is
exfiltration or under-registration, and neither is hidden inside
a single average.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import drought, ranking, specs
from settlepoint.network import get_catchment
from settlepoint.store import Store

Row = dict[str, Any]


def _low_streak(observations: list[Row]) -> int:
    """Consecutive calendar days ending at the latest below watch."""
    streak = 0
    expected: date | None = None
    for obs in reversed(observations):
        day = specs.parse_date(str(obs["observed_on"]), "observed_on")
        if obs["implied_stage"] == "normal":
            break
        if expected is not None and day != expected:
            break
        streak += 1
        expected = date.fromordinal(day.toordinal() - 1)
    return streak


def _flow_slope(observations: list[Row]) -> float | None:
    """Least-squares flow change per day over the last 14 records."""
    recent = observations[-14:]
    if len(recent) < 3:
        return None
    first = specs.parse_date(str(recent[0]["observed_on"]), "observed_on")
    points = [
        (
            (specs.parse_date(str(o["observed_on"]), "observed_on") - first).days,
            float(o["flow_m3d"]),
        )
        for o in recent
    ]
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    # Observation dates are unique per plan, so denom is positive.
    denom = sum((x - mean_x) ** 2 for x, _ in points)
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / denom


def assess_plan(store: Store, plan_code: str) -> Row:
    """Escalation and flushing recommendation for one drought plan."""
    plan = drought.get_plan(store, plan_code)
    observations = drought.list_observations(store, str(plan["code"]))
    current = str(plan["current_stage"])
    if not observations:
        return {
            "plan_code": plan["code"],
            "catchment_code": plan["catchment_code"],
            "current_stage": current,
            "recommendation": "insufficient_data",
            "partial": True,
        }
    latest = observations[-1]
    implied = str(latest["implied_stage"])
    order = drought.STAGE_ORDER
    if order[implied] > order[current]:
        recommendation, target = "escalate", implied
    elif order[implied] < order[current]:
        recommendation = "de_escalate"
        target = specs.DROUGHT_STAGES[order[current] - 1]
    else:
        recommendation, target = "maintain", current
    flushed_days = [o for o in observations if int(o["flushed"])]
    latest_day = specs.parse_date(str(latest["observed_on"]), "observed_on")
    days_since_flush = (
        (latest_day - specs.parse_date(str(flushed_days[-1]["observed_on"]), "observed_on")).days
        if flushed_days
        else None
    )
    slope = _flow_slope(observations)
    severe = float(plan["severe_flow_m3d"])
    days_to_severe = None
    if float(latest["flow_m3d"]) <= severe:
        days_to_severe = 0.0
    elif slope is not None and slope < 0:
        days_to_severe = round((float(latest["flow_m3d"]) - severe) / -slope, 1)
    return {
        "plan_code": plan["code"],
        "catchment_code": plan["catchment_code"],
        "plant_code": plan["plant_code"],
        "current_stage": current,
        "implied_stage": implied,
        "recommendation": recommendation,
        "recommended_stage": target,
        "latest_observation": latest,
        "low_flow_streak_days": _low_streak(observations),
        "observations": len(observations),
        "flow_slope_m3d_per_day": round(slope, 2) if slope is not None else None,
        "days_to_severe_at_slope": days_to_severe,
        "flushing_due": bool(latest["flushing_due"]),
        "days_since_flush": days_since_flush,
        "partial": slope is None,
    }


def water_balance(
    store: Store, plan_code: str, since: str | None = None, until: str | None = None
) -> Row:
    """Dry-day flow against expected sanitary flow for a catchment."""
    plan = drought.get_plan(store, plan_code)
    catchment = get_catchment(store, str(plan["catchment_code"]))
    observations = drought.list_observations(store, str(plan["code"]), since, until)
    dry = [o for o in observations if float(o["rainfall_mm"]) < drought.DRY_DAY_RAINFALL_MM]
    population = int(catchment["population_equivalent"])
    expected = population * float(plan["expected_per_capita_lpd"]) / 1000.0
    mean_dry = ranking.mean(ranking.field_values(dry, "flow_m3d"), 1)
    balance = round(mean_dry - expected, 1) if mean_dry is not None and expected else None
    if balance is None:
        classification = "unknown"
    elif balance > 0.1 * expected:
        classification = "infiltration_excess"
    elif balance < -0.1 * expected:
        classification = "exfiltration_or_under_registration"
    else:
        classification = "balanced"
    return {
        "plan_code": plan["code"],
        "catchment_code": plan["catchment_code"],
        "population_equivalent": population,
        "expected_sanitary_flow_m3d": round(expected, 1),
        "observations": len(observations),
        "dry_days": len(dry),
        "mean_dry_flow_m3d": mean_dry,
        "balance_m3d": balance,
        "balance_pct_of_expected": ranking.pct(balance, expected) if balance is not None else None,
        "classification": classification,
        "mean_flow_m3d": ranking.mean(ranking.field_values(observations, "flow_m3d"), 1),
        "total_rainfall_mm": ranking.total(observations, "rainfall_mm", 1),
        "partial": not dry or population == 0,
    }


def plan_summary(
    store: Store, plan_code: str, since: str | None = None, until: str | None = None
) -> Row:
    """Period totals: stage days, flushing and risk-day counts."""
    plan = drought.get_plan(store, plan_code)
    observations = drought.list_observations(store, str(plan["code"]), since, until)
    stage_days = dict.fromkeys(specs.DROUGHT_STAGES, 0)
    for obs in observations:
        stage_days[str(obs["implied_stage"])] += 1
    flows = ranking.field_values(observations, "flow_m3d")
    return {
        "plan_code": plan["code"],
        "catchment_code": plan["catchment_code"],
        "current_stage": plan["current_stage"],
        "observations": len(observations),
        "mean_flow_m3d": ranking.mean(flows, 1),
        "min_flow_m3d": min(flows) if flows else None,
        "mean_flow_ratio_pct": ranking.mean(
            ranking.field_values(observations, "flow_ratio_pct"), 1
        ),
        "stage_days": stage_days,
        "flushing_due_days": sum(1 for o in observations if o["flushing_due"]),
        "flushed_days": sum(1 for o in observations if int(o["flushed"])),
        "high_sediment_days": sum(1 for o in observations if o["sediment_risk"] == "high"),
        "high_odour_days": sum(1 for o in observations if o["odour_risk"] == "high"),
        "total_rainfall_mm": ranking.total(observations, "rainfall_mm", 1),
        "partial": not observations,
    }


def plan_trend(store: Store, plan_code: str) -> Row:
    """Monthly mean flow, ratio and low-stage days for one plan."""
    plan = drought.get_plan(store, plan_code)
    observations = drought.list_observations(store, str(plan["code"]))

    def metrics(rows: list[Row]) -> Row:
        return {
            "mean_flow_m3d": ranking.mean(ranking.field_values(rows, "flow_m3d"), 1),
            "mean_flow_ratio_pct": ranking.mean(ranking.field_values(rows, "flow_ratio_pct"), 1),
            "low_stage_days": sum(1 for o in rows if o["implied_stage"] != "normal"),
            "total_rainfall_mm": ranking.total(rows, "rainfall_mm", 1),
        }

    entries = [
        {"month": month, "days": len(rows), **metrics(rows)}
        for month, rows in ranking.monthly_groups(observations, "observed_on")
    ]
    return {"plan_code": plan["code"], "months": entries, "partial": not entries}


def compare_plans(store: Store, since: str, until: str) -> Row:
    """All drought plans over one period, driest mean ratio first."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        plan_summary(store, str(plan["code"]), start, end) for plan in drought.list_plans(store)
    ]
    ranked = sorted(
        summaries,
        key=lambda s: (
            s["mean_flow_ratio_pct"] is None,
            s["mean_flow_ratio_pct"] or 0.0,
            str(s["plan_code"]),
        ),
    )
    measured = [s for s in ranked if s["mean_flow_ratio_pct"] is not None]
    return {
        "since": start,
        "until": end,
        "plans": ranked,
        "driest_plan": measured[0]["plan_code"] if measured else None,
        "partial": not ranked or any(s["partial"] for s in ranked),
    }
