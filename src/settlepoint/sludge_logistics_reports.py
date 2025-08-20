"""Reporting over sludge logistics: variance, fleet, backhaul, watchlist.

Every report reads the same frozen assignment rows the optimiser
wrote, so planned and delivered figures cannot drift apart. The
backhaul scan states its saving assumption inline: a return-leg
pickup is charged a quarter of the separate load's vehicle cost as
detour, and the saving is the rest.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, sludge_logistics_runs
from settlepoint.errors import invalid
from settlepoint.store import Store

Row = dict[str, Any]
BACKHAUL_DETOUR_PCT = 25
AGEING_DAYS = 14
WATCH_FILL_PCT = 85.0


def run_variance(store: Store, code: str) -> Row:
    """Planned versus delivered tonnage and cost for one run."""
    run = sludge_logistics_runs.get_run(store, code)
    rows = [row for row in run["assignment_rows"] if row["status"] == "assigned"]
    delivered = [row for row in rows if row["actual_wet_tonnes"] is not None]
    entries = []
    for row in rows:
        actual_wet = row["actual_wet_tonnes"]
        entries.append(
            {
                "assignment_code": row["code"],
                "batch_code": row["batch_code"],
                "outlet_code": row["outlet_code"],
                "vehicle_code": row["vehicle_code"],
                "load_code": row["load_code"],
                "planned_wet_tonnes": row["wet_tonnes"],
                "actual_wet_tonnes": actual_wet,
                "wet_variance_tonnes": round(float(actual_wet) - float(row["wet_tonnes"]), 3)
                if actual_wet is not None
                else None,
                "planned_cost_cents": row["cost_cents"],
                "actual_cost_cents": row["actual_cost_cents"],
                "cost_variance_cents": int(row["actual_cost_cents"]) - int(row["cost_cents"])
                if row["actual_cost_cents"] is not None
                else None,
            }
        )
    planned_cost = sum(int(row["cost_cents"]) for row in delivered)
    actual_cost = sum(int(row["actual_cost_cents"]) for row in delivered)
    return {
        "run_code": run["code"],
        "status": run["status"],
        "assignments": entries,
        "delivered": len(delivered),
        "outstanding": len(rows) - len(delivered),
        "unassigned_rows": run["unassigned_rows"],
        "planned_wet_tonnes": ranking.total(delivered, "wet_tonnes", 3),
        "actual_wet_tonnes": ranking.total(delivered, "actual_wet_tonnes", 3),
        "planned_cost_cents": planned_cost,
        "actual_cost_cents": actual_cost,
        "cost_variance_cents": actual_cost - planned_cost,
        "cost_variance_pct": ranking.pct(actual_cost - planned_cost, planned_cost),
        "partial": len(delivered) != len(rows) or bool(run["unassigned_rows"]),
    }


def compare_runs(store: Store, code: str, other_code: str) -> Row:
    """Compare two runs as alternatives: totals and the cheaper dry tonne."""
    first = sludge_logistics_runs.get_run(store, code)
    second = sludge_logistics_runs.get_run(store, other_code)
    if first["code"] == second["code"]:
        raise invalid("other", "compare a run with a different run")

    def brief(run: Row) -> Row:
        keys = (
            "code",
            "week_start",
            "objective",
            "status",
            "loads",
            "assigned_wet_tonnes",
            "assigned_dry_tonnes",
            "unassigned_wet_tonnes",
            "total_cost_cents",
            "co2_kg",
            "cost_per_dry_tonne_cents",
        )
        return {key: run[key] for key in keys}

    first_cost = first["cost_per_dry_tonne_cents"]
    second_cost = second["cost_per_dry_tonne_cents"]
    cheaper = None
    if first_cost is not None and second_cost is not None and first_cost != second_cost:
        cheaper = first["code"] if first_cost < second_cost else second["code"]
    return {
        "run": brief(first),
        "other": brief(second),
        "cost_difference_cents": int(second["total_cost_cents"]) - int(first["total_cost_cents"]),
        "co2_difference_kg": round(float(second["co2_kg"]) - float(first["co2_kg"]), 2),
        "unassigned_difference_wet_tonnes": round(
            float(second["unassigned_wet_tonnes"]) - float(first["unassigned_wet_tonnes"]), 3
        ),
        "cheaper_per_dry_tonne": cheaper,
        "partial": bool(first["partial"] or second["partial"]),
    }
