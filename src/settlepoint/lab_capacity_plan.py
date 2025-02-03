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
    # Only benches with scheduled demand count toward the total: a
    # quiet bench's headroom cannot clear another bench's queue.
    total_capacity = sum(
        int(group["capacity_samples"]) for group in groups if int(group["demand_samples"]) > 0
    )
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


def utilisation(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Recorded demand against effective capacity over a period.

    Capacity for a group is its effective daily rate (as at the
    period start) times the number of recorded days for that group,
    so unrecorded days neither inflate nor hide utilisation.
    """
    start, end, _days = _window(since, until)
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT method_group, COUNT(*) AS recorded_days,"
        " SUM(demand_samples) AS demand, SUM(completed_samples) AS completed,"
        " SUM(backlog_samples) AS backlog, SUM(outsourced_samples) AS outsourced,"
        " SUM(overtime_cents) AS overtime_cents, SUM(outsource_cents) AS outsource_cents"
        " FROM lab_capacity_days WHERE plant_code = ? AND day BETWEEN ? AND ?"
        " GROUP BY method_group ORDER BY method_group",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    capacities = group_capacities(store, str(plant["code"]), start.isoformat())
    groups = []
    for row in rows:
        capacity = capacities[str(row["method_group"])]
        effective = int(capacity["effective_capacity"])
        recorded = int(row["recorded_days"])
        demand = int(row["demand"])
        groups.append(
            {
                **capacity,
                "recorded_days": recorded,
                "demand_samples": demand,
                "completed_samples": int(row["completed"]),
                "backlog_samples": int(row["backlog"]),
                "outsourced_samples": int(row["outsourced"]),
                "capacity_samples": effective * recorded,
                "utilisation_pct": ranking.pct(demand, effective * recorded),
                "completion_pct": ranking.pct(int(row["completed"]), demand),
                "overtime_cents": int(row["overtime_cents"]),
                "outsource_cents": int(row["outsource_cents"]),
            }
        )
    demand_total = sum(int(group["demand_samples"]) for group in groups)
    capacity_total = sum(int(group["capacity_samples"]) for group in groups)
    over = [group for group in groups if int(group["demand_samples"]) > int(group["capacity_samples"])]
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "demand_samples": demand_total,
        "capacity_samples": capacity_total,
        "utilisation_pct": ranking.pct(demand_total, capacity_total),
        "over_capacity_groups": [str(group["method_group"]) for group in over],
        "groups": groups,
        "partial": not groups,
    }


def backlog_ageing(store: Store, plant_code: str, as_of: str | None = None) -> Row:
    """Ageing of open ``lab_sla`` jobs, grouped to benches.

    The queue itself is owned by ``lab_sla``; this view only
    re-groups its open jobs by method group and age bucket so a
    capacity decision can see which bench the queue sits on.
    """
    plant = plants.get_plant(store, plant_code)
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    stamp = specs.format_datetime(moment)
    age_hours = "(julianday(?) - julianday(received_at)) * 24"
    rows = store.query_all(
        f"SELECT parameter, COUNT(*) AS open_jobs, SUM(due_at < ?) AS overdue,"
        f" SUM({age_hours} < 24) AS under_1d,"
        f" SUM({age_hours} >= 24 AND {age_hours} < 72) AS d1_3,"
        f" SUM({age_hours} >= 72 AND {age_hours} < 168) AS d3_7,"
        f" SUM({age_hours} >= 168) AS over_7d, MAX({age_hours}) AS oldest_hours"
        " FROM lab_jobs WHERE plant_code = ?"
        " AND status IN ('received', 'in_analysis') GROUP BY parameter",
        (stamp, stamp, stamp, stamp, stamp, stamp, stamp, stamp, plant["code"]),
    )
    groups: dict[str, Row] = {}
    for row in rows:
        group_name = lab_capacity.PARAMETER_GROUPS[str(row["parameter"])]
        entry = groups.setdefault(
            group_name,
            {
                "method_group": group_name,
                "open_jobs": 0,
                "overdue": 0,
                "age_buckets": {"under_1d": 0, "1_to_3d": 0, "3_to_7d": 0, "over_7d": 0},
                "oldest_age_hours": None,
            },
        )
        entry["open_jobs"] = int(entry["open_jobs"]) + int(row["open_jobs"])
        entry["overdue"] = int(entry["overdue"]) + int(row["overdue"] or 0)
        buckets = entry["age_buckets"]
        buckets["under_1d"] += int(row["under_1d"] or 0)
        buckets["1_to_3d"] += int(row["d1_3"] or 0)
        buckets["3_to_7d"] += int(row["d3_7"] or 0)
        buckets["over_7d"] += int(row["over_7d"] or 0)
        oldest = round(float(row["oldest_hours"]), 2) if row["oldest_hours"] is not None else None
        if oldest is not None and (
            entry["oldest_age_hours"] is None or oldest > float(entry["oldest_age_hours"])
        ):
            entry["oldest_age_hours"] = oldest
    ordered = [groups[name] for name in lab_capacity.METHOD_GROUPS if name in groups]
    return {
        "plant_code": plant["code"],
        "as_of": stamp,
        "open_jobs": sum(int(group["open_jobs"]) for group in ordered),
        "overdue": sum(int(group["overdue"]) for group in ordered),
        "groups": ordered,
        "partial": not ordered,
    }


def cost_compare(
    store: Store,
    plant_code: str,
    since: str,
    until: str,
    overtime_per_sample: str,
    outsource_per_sample: str,
    *,
    overtime_samples_per_hour: float = 5.0,
) -> Row:
    """Cost of clearing forecast excess by overtime versus outsourcing.

    Excess is the forecast demand above effective capacity, summed
    per group (a surplus bench cannot clear another bench's queue).
    Rates are per sample in exact cents; overtime hours follow from
    the stated throughput so the roster impact is visible too.
    """
    overtime_cents = specs.parse_money_cents(overtime_per_sample, "overtime_per_sample")
    outsource_cents = specs.parse_money_cents(outsource_per_sample, "outsource_per_sample")
    throughput = specs.require_positive(overtime_samples_per_hour, "overtime_samples_per_hour")
    forecast = forecast_demand(store, plant_code, since, until)
    excess = int(forecast["excess_samples"])
    overtime_total = excess * overtime_cents
    outsource_total = excess * outsource_cents
    if excess == 0:
        recommendation = "within_capacity"
    elif overtime_total < outsource_total:
        recommendation = "overtime"
    elif outsource_total < overtime_total:
        recommendation = "outsource"
    else:
        recommendation = "either"
    return {
        "plant_code": forecast["plant_code"],
        "since": forecast["since"],
        "until": forecast["until"],
        "excess_samples": excess,
        "bottleneck_group": forecast["bottleneck_group"],
        "overtime_cents_per_sample": overtime_cents,
        "outsource_cents_per_sample": outsource_cents,
        "overtime_total_cents": overtime_total,
        "overtime_total": specs.format_money(overtime_total),
        "outsource_total_cents": outsource_total,
        "outsource_total": specs.format_money(outsource_total),
        "saving_cents": abs(overtime_total - outsource_total),
        "saving": specs.format_money(abs(overtime_total - outsource_total)),
        "overtime_hours": round(excess / throughput, 2),
        "recommendation": recommendation,
        "groups": [
            {
                "method_group": group["method_group"],
                "excess_samples": group["excess_samples"],
                "bottleneck": group["bottleneck"],
            }
            for group in forecast["groups"]
        ],
        "partial": bool(forecast["partial"]),
    }


def what_if(
    store: Store,
    plant_code: str,
    since: str,
    until: str,
    method_group: str,
    *,
    add_resource_capacity: int = 0,
    add_analyst_capacity: int = 0,
    outsource_per_sample: str = "0",
) -> Row:
    """Forecast one group again with extra instrument/analyst capacity.

    Adding only the non-binding side changes nothing, which is the
    point: the result names the bottleneck before and after so a
    purchase that cannot help is visible before it is made.
    """
    group = lab_capacity.require_group(method_group)
    added_resource = specs.require_whole(add_resource_capacity, "add_resource_capacity", 0, 100000)
    added_analyst = specs.require_whole(add_analyst_capacity, "add_analyst_capacity", 0, 100000)
    if added_resource == 0 and added_analyst == 0:
        raise invalid("add_resource_capacity", "state extra resource or analyst capacity")
    outsource_cents = specs.parse_money_cents(outsource_per_sample, "outsource_per_sample")
    forecast = forecast_demand(store, plant_code, since, until)
    days = int(forecast["days"])
    current = next(
        (entry for entry in forecast["groups"] if entry["method_group"] == group),
        None,
    )
    if current is None:
        capacities = group_capacities(store, str(forecast["plant_code"]), str(forecast["since"]))
        current = {
            **capacities[group],
            "demand_samples": 0,
            "capacity_samples": int(capacities[group]["effective_capacity"]) * days,
            "excess_samples": 0,
        }
    resource_after = int(current["resource_capacity"]) + added_resource
    analyst_after = int(current["analyst_capacity"]) + added_analyst
    effective_after = min(resource_after, analyst_after)
    demand = int(current["demand_samples"])
    excess_after = max(demand - effective_after * days, 0)
    excess_before = int(current["excess_samples"])
    if resource_after == 0 and analyst_after == 0:
        bottleneck_after = "none"
    elif resource_after < analyst_after:
        bottleneck_after = "resource"
    elif analyst_after < resource_after:
        bottleneck_after = "analyst"
    else:
        bottleneck_after = "both"
    avoided = max(excess_before - excess_after, 0)
    return {
        "plant_code": forecast["plant_code"],
        "since": forecast["since"],
        "until": forecast["until"],
        "method_group": group,
        "demand_samples": demand,
        "effective_capacity_before": int(current["effective_capacity"]),
        "effective_capacity_after": effective_after,
        "bottleneck_before": current["bottleneck"],
        "bottleneck_after": bottleneck_after,
        "utilisation_pct_before": ranking.pct(demand, int(current["capacity_samples"])),
        "utilisation_pct_after": ranking.pct(demand, effective_after * days),
        "excess_before": excess_before,
        "excess_after": excess_after,
        "excess_avoided": avoided,
        "outsource_avoided_cents": avoided * outsource_cents,
        "outsource_avoided": specs.format_money(avoided * outsource_cents),
        "partial": bool(forecast["partial"]),
    }


def capacity_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Recorded throughput, backlog and relief cost for one plant period."""
    start, end, _days = _window(since, until)
    plant = plants.get_plant(store, plant_code)
    row = store.query_one_required(
        "SELECT COUNT(*) AS recorded_days, COUNT(DISTINCT day) AS days,"
        " COALESCE(SUM(demand_samples), 0) AS demand,"
        " COALESCE(SUM(completed_samples), 0) AS completed,"
        " COALESCE(SUM(backlog_samples), 0) AS backlog,"
        " COALESCE(SUM(outsourced_samples), 0) AS outsourced,"
        " COALESCE(SUM(overtime_cents), 0) AS overtime_cents,"
        " COALESCE(SUM(outsource_cents), 0) AS outsource_cents,"
        " COALESCE(MAX(backlog_samples), 0) AS peak_backlog"
        " FROM lab_capacity_days WHERE plant_code = ? AND day BETWEEN ? AND ?",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    by_group = store.query_all(
        "SELECT method_group, SUM(demand_samples) AS demand,"
        " SUM(completed_samples) AS completed, SUM(backlog_samples) AS backlog"
        " FROM lab_capacity_days WHERE plant_code = ? AND day BETWEEN ? AND ?"
        " GROUP BY method_group ORDER BY method_group",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    demand = int(row["demand"])
    completed = int(row["completed"])
    overtime = int(row["overtime_cents"])
    outsource = int(row["outsource_cents"])
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "recorded_days": int(row["recorded_days"]),
        "days": int(row["days"]),
        "demand_samples": demand,
        "completed_samples": completed,
        "completion_pct": ranking.pct(completed, demand),
        "backlog_samples": int(row["backlog"]),
        "peak_backlog_samples": int(row["peak_backlog"]),
        "outsourced_samples": int(row["outsourced"]),
        "overtime_cents": overtime,
        "outsource_cents": outsource,
        "relief_cents": overtime + outsource,
        "relief_cost": specs.format_money(overtime + outsource),
        "by_group": [
            {
                "method_group": entry["method_group"],
                "demand_samples": int(entry["demand"]),
                "completed_samples": int(entry["completed"]),
                "completion_pct": ranking.pct(int(entry["completed"]), int(entry["demand"])),
                "backlog_samples": int(entry["backlog"]),
            }
            for entry in by_group
        ],
        "partial": int(row["recorded_days"]) == 0,
    }


def capacity_trend(store: Store, plant_code: str) -> Row:
    """Monthly completion and backlog for one plant."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(day, 1, 7) AS month, SUM(demand_samples) AS demand,"
        " SUM(completed_samples) AS completed, SUM(backlog_samples) AS backlog,"
        " SUM(overtime_cents + outsource_cents) AS relief_cents"
        " FROM lab_capacity_days WHERE plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "demand_samples": int(row["demand"]),
            "completed_samples": int(row["completed"]),
            "completion_pct": ranking.pct(int(row["completed"]), int(row["demand"])),
            "backlog_samples": int(row["backlog"]),
            "relief_cents": int(row["relief_cents"]),
        }
        for row in rows
    ]
    return {
        "plant_code": plant["code"],
        "months": months,
        **ranking.best_worst_months(months, "completion_pct"),
    }


def compare_capacity(store: Store, since: str, until: str) -> Row:
    """Rank plants by recorded completion percentage."""
    return ranking.compare_plants(
        store, since, until, capacity_summary, "completion_pct", "best_completion"
    )
