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

from settlepoint import drought, specs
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
    denom = sum((x - mean_x) ** 2 for x, _ in points)
    if denom == 0:
        return None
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

