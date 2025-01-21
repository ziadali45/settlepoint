"""Laboratory capacity planning: forecast, utilisation and costing.

Demand comes from ``sampling`` schedules grouped to benches through
``lab_capacity.PARAMETER_GROUPS``; capacity is the effective
(resource/analyst minimum) daily rate. Money is integer cents.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

from settlepoint import lab_capacity, plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

Row = dict[str, Any]
MAX_FORECAST_DAYS = 366


def group_capacities(store: Store, plant_code: str, on_date: str) -> dict[str, Row]:
    """Per-group daily capacity; analyst side needs an unexpired skill.

    Effective capacity is the minimum of the two sides and the
    bottleneck names the binding one (``both``/``none`` on ties).
    """
    day = specs.parse_date(on_date, "on_date").isoformat()
    resources = store.query_all(
        "SELECT method_group, COALESCE(SUM(daily_capacity), 0) AS capacity,"
        " COUNT(*) AS resources FROM lab_resources"
        " WHERE plant_code = ? AND status = 'active' GROUP BY method_group",
        (plant_code,),
    )
    analysts = store.query_all(
        "SELECT s.method_group AS method_group,"
        " COALESCE(SUM(a.daily_capacity), 0) AS capacity,"
        " COUNT(DISTINCT a.code) AS analysts"
        " FROM lab_analyst_skills s JOIN lab_analysts a ON a.code = s.analyst_code"
        " WHERE a.plant_code = ? AND a.status = 'active'"
        " AND s.certified_on <= ? AND (s.expires_on IS NULL OR s.expires_on >= ?)"
        " GROUP BY s.method_group",
        (plant_code, day, day),
    )
    by_group: dict[str, Row] = {
        group: {
            "method_group": group,
            "resource_capacity": 0,
            "analyst_capacity": 0,
            "resources": 0,
            "analysts": 0,
        }
        for group in lab_capacity.METHOD_GROUPS
    }
    for row in resources:
        entry = by_group[str(row["method_group"])]
        entry["resource_capacity"] = int(row["capacity"])
        entry["resources"] = int(row["resources"])
    for row in analysts:
        entry = by_group[str(row["method_group"])]
        entry["analyst_capacity"] = int(row["capacity"])
        entry["analysts"] = int(row["analysts"])
    for entry in by_group.values():
        resource_cap = int(entry["resource_capacity"])
        analyst_cap = int(entry["analyst_capacity"])
        entry["effective_capacity"] = min(resource_cap, analyst_cap)
        if resource_cap == 0 and analyst_cap == 0:
            entry["bottleneck"] = "none"
        elif resource_cap < analyst_cap:
            entry["bottleneck"] = "resource"
        elif analyst_cap < resource_cap:
            entry["bottleneck"] = "analyst"
        else:
            entry["bottleneck"] = "both"
    return by_group


def _window(since: str, until: str) -> tuple[date, date, int]:
    start_text, end_text = specs.require_date_range(since, until)
    start = specs.parse_date(start_text, "since")
    end = specs.parse_date(end_text, "until")
    days = (end - start).days + 1
    if days > MAX_FORECAST_DAYS:
        raise invalid("until", f"forecast window is at most {MAX_FORECAST_DAYS} days")
    return start, end, days


def forecast_demand(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Scheduled demand against effective capacity, per group.

    Occurrences step by frequency from the next due date, projected
    into the window on the same phase (weekly stays on its weekday).
    """
    start, end, days = _window(since, until)
    plant = plants.get_plant(store, plant_code)
    schedules = store.query_all(
        "SELECT parameter, frequency_days, next_due_on FROM sampling_schedules"
        " WHERE plant_code = ? AND active = 1 ORDER BY code",
        (plant["code"],),
    )
    demand: dict[str, int] = dict.fromkeys(lab_capacity.METHOD_GROUPS, 0)
    daily: dict[str, dict[date, int]] = {group: {} for group in lab_capacity.METHOD_GROUPS}
    for schedule in schedules:
        group = lab_capacity.PARAMETER_GROUPS[str(schedule["parameter"])]
        frequency = int(schedule["frequency_days"])
        due = specs.parse_date(str(schedule["next_due_on"]), "next_due_on")
        if due < start:
            steps = math.ceil((start - due).days / frequency)
            due += timedelta(days=steps * frequency)
        while due <= end:
            demand[group] += 1
            daily[group][due] = daily[group].get(due, 0) + 1
            due += timedelta(days=frequency)
    capacities = group_capacities(store, str(plant["code"]), start.isoformat())
    groups = []
    for group in lab_capacity.METHOD_GROUPS:
        capacity = capacities[group]
        effective = int(capacity["effective_capacity"])
        total_capacity = effective * days
        peak = max(daily[group].values(), default=0)
        if demand[group] == 0 and effective == 0:
            continue
        groups.append(
            {
                **capacity,
                "demand_samples": demand[group],
                "capacity_samples": total_capacity,
                "utilisation_pct": ranking.pct(demand[group], total_capacity),
                "peak_day_demand": peak,
                "peak_utilisation_pct": ranking.pct(peak, effective),
                "excess_samples": max(demand[group] - total_capacity, 0),
                "headroom_samples": max(total_capacity - demand[group], 0),
            }
        )
    total_demand = sum(demand.values())
    total_capacity = sum(int(group["capacity_samples"]) for group in groups)
    bottleneck = max(groups, key=lambda g: int(g["excess_samples"]), default=None)
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "days": days,
        "schedules": len(schedules),
        "demand_samples": total_demand,
        "capacity_samples": total_capacity,
        "utilisation_pct": ranking.pct(total_demand, total_capacity),
        "excess_samples": sum(int(group["excess_samples"]) for group in groups),
        "bottleneck_group": bottleneck["method_group"]
        if bottleneck and int(bottleneck["excess_samples"]) > 0
        else None,
        "groups": groups,
        "partial": not schedules,
    }
