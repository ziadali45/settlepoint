"""Laboratory capacity costing: relief options and recorded cost.

Prices the ``lab_capacity_plan`` forecast excess and summarises
recorded throughput and relief cost; money is integer cents.
"""

from __future__ import annotations

from settlepoint import lab_capacity, plants, ranking, ranking_trends, specs
from settlepoint.errors import invalid
from settlepoint.lab_capacity_plan import (
    Row,
    bottleneck_name,
    capacity_window,
    forecast_demand,
    group_capacities,
)
from settlepoint.store import Store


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
    saving = abs(overtime_total - outsource_total)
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
        "saving_cents": saving,
        "saving": specs.format_money(saving),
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
    current = next((entry for entry in forecast["groups"] if entry["method_group"] == group), None)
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
    bottleneck_after = bottleneck_name(resource_after, analyst_after)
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
    start, end, _days = capacity_window(since, until)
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
        **ranking_trends.best_worst_months(months, "completion_pct"),
    }


def compare_capacity(store: Store, since: str, until: str) -> Row:
    """Rank plants by recorded completion percentage."""
    return ranking.compare_plants(
        store, since, until, capacity_summary, "completion_pct", "best_completion"
    )
