"""Delivery recording and reporting for sludge route plans.

Confirmation freezes a built plan; each allocation then takes one
delivery record (actual wet tonnes, actual cost, date), and the
last delivery completes the plan. Variance, the weekly schedule
and outlet utilisation read the same allocation rows, so planned
and delivered figures can never drift apart.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import plants, ranking, sludge, sludge_routes, specs
from settlepoint.errors import conflict, invalid
from settlepoint.sludge_route_plans import PLAN_TRANSITIONS, allocations_of, get_plan
from settlepoint.store import Store, require_actor


def transition_plan(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    """Confirm or cancel a plan; completion comes from deliveries."""
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.SLUDGE_PLAN_STATUSES, "status")
    if target == "completed":
        raise invalid("status", "a plan completes when every allocation is delivered")
    with store.transaction():
        plan = store.fetch_code("sludge_route_plans", "sludge route plan", code)
        specs.require_transition("sludge route plan", PLAN_TRANSITIONS, str(plan["status"]), target)
        rows = allocations_of(store, str(plan["code"]))
        if target == "confirmed" and not rows:
            raise conflict("an empty plan cannot be confirmed; build it first")
        if target == "cancelled" and any(row["actual_wet_tonnes"] is not None for row in rows):
            raise conflict("deliveries are recorded; a partly delivered plan cannot cancel")
        store.execute(
            "UPDATE sludge_route_plans SET status = ? WHERE code = ?", (target, plan["code"])
        )
        store.audit(actor, "status", "sludge_route_plan", str(plan["code"]), target)
    return get_plan(store, str(plan["code"]))


def record_actual(
    store: Store,
    actor: str | None,
    allocation_code: str,
    actual_wet_tonnes: float,
    actual_cost_cents: int,
    delivered_on: str,
) -> dict[str, Any]:
    """Record one delivered load; the last one completes the plan."""
    actor = require_actor(actor)
    wet = specs.require_positive(actual_wet_tonnes, "actual_wet_tonnes")
    if actual_cost_cents < 0:
        raise invalid("actual_cost_cents", "must not be negative")
    delivered = specs.parse_date(delivered_on, "delivered_on")
    with store.transaction():
        row = store.fetch_code(
            "sludge_route_allocations", "sludge route allocation", allocation_code
        )
        plan = store.fetch_code("sludge_route_plans", "sludge route plan", str(row["plan_code"]))
        if plan["status"] != "confirmed":
            raise conflict(f"plan is {plan['status']}; deliveries need a confirmed plan")
        if row["actual_wet_tonnes"] is not None:
            raise conflict("delivery already recorded for this allocation")
        monday = specs.parse_date(str(plan["week_start"]), "week_start")
        if delivered < monday or delivered > monday + timedelta(days=13):
            raise invalid("delivered_on", "must fall in the plan week or the week after")
        store.execute(
            "UPDATE sludge_route_allocations SET actual_wet_tonnes = ?,"
            " actual_cost_cents = ?, delivered_on = ? WHERE code = ?",
            (wet, actual_cost_cents, delivered.isoformat(), row["code"]),
        )
        rows = allocations_of(store, str(plan["code"]))
        complete = all(item["actual_wet_tonnes"] is not None for item in rows)
        if complete:
            store.execute(
                "UPDATE sludge_route_plans SET status = 'completed' WHERE code = ?", (plan["code"],)
            )
        store.audit(actor, "deliver", "sludge_route_allocation", str(row["code"]), str(wet))
    updated = store.fetch_code(
        "sludge_route_allocations", "sludge route allocation", allocation_code
    )
    return {**updated, "plan_status": "completed" if complete else "confirmed"}


def plan_variance(store: Store, code: str) -> dict[str, Any]:
    """Planned versus delivered tonnage and cost, per allocation."""
    plan = get_plan(store, code)
    rows = plan["allocation_rows"]
    delivered = [row for row in rows if row["actual_wet_tonnes"] is not None]
    entries = []
    for row in rows:
        actual_wet = row["actual_wet_tonnes"]
        entries.append(
            {
                "allocation_code": row["code"],
                "batch_code": row["batch_code"],
                "outlet_code": row["outlet_code"],
                "planned_wet_tonnes": row["wet_tonnes"],
                "actual_wet_tonnes": actual_wet,
                "wet_variance_tonnes": (
                    round(float(actual_wet) - float(row["wet_tonnes"]), 3)
                    if actual_wet is not None
                    else None
                ),
                "planned_cost_cents": row["cost_cents"],
                "actual_cost_cents": row["actual_cost_cents"],
                "cost_variance_cents": (
                    int(row["actual_cost_cents"]) - int(row["cost_cents"])
                    if row["actual_cost_cents"] is not None
                    else None
                ),
            }
        )
    planned_cost = sum(int(row["cost_cents"]) for row in delivered)
    actual_cost = sum(int(row["actual_cost_cents"]) for row in delivered)
    return {
        "plan_code": plan["code"],
        "status": plan["status"],
        "allocations": entries,
        "delivered": len(delivered),
        "outstanding": len(rows) - len(delivered),
        "planned_wet_tonnes": ranking.total(delivered, "wet_tonnes", 3),
        "actual_wet_tonnes": ranking.total(delivered, "actual_wet_tonnes", 3),
        "planned_cost_cents": planned_cost,
        "actual_cost_cents": actual_cost,
        "cost_variance_cents": actual_cost - planned_cost,
        "cost_variance_pct": ranking.pct(actual_cost - planned_cost, planned_cost),
        "partial": len(delivered) != len(rows),
    }


def _week_allocations(store: Store, plant_code: str, week_start: str) -> list[dict[str, Any]]:
    monday = specs.parse_date(week_start, "week_start")
    if monday.weekday() != 0:
        raise invalid("week_start", "must be a Monday")
    return store.query_all(
        "SELECT a.*, p.code AS plan_code FROM sludge_route_allocations a"
        " JOIN sludge_route_plans p ON p.code = a.plan_code"
        " WHERE p.plant_code = ? AND p.week_start = ?"
        " AND p.status IN ('draft', 'confirmed', 'completed')"
        " ORDER BY a.scheduled_on, a.outlet_code, a.code",
        (plant_code, monday.isoformat()),
    )


def weekly_schedule(store: Store, plant_code: str, week_start: str) -> dict[str, Any]:
    """Day-by-day loads for a plant-week plus eligible unplanned cake."""
    plant = plants.get_plant(store, plant_code)
    rows = _week_allocations(store, str(plant["code"]), week_start)
    days: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        days.setdefault(str(row["scheduled_on"]), []).append(row)
    planned = {str(row["batch_code"]) for row in rows}
    unplanned = [
        {
            "batch_code": batch["code"],
            "wet_tonnes": batch["wet_tonnes"],
            "dry_tonnes": batch["dry_tonnes"],
            "status": batch["status"],
        }
        for batch in sludge.list_sludge_batches(store, str(plant["code"]))
        if batch["status"] in sludge_routes.ELIGIBLE_BATCH_STATUSES
        and str(batch["code"]) not in planned
    ]
    return {
        "plant_code": plant["code"],
        "week_start": week_start,
        "days": [
            {
                "date": day,
                "loads": len(day_rows),
                "wet_tonnes": ranking.total(day_rows, "wet_tonnes", 3),
                "cost_cents": sum(int(row["cost_cents"]) for row in day_rows),
                "allocations": day_rows,
            }
            for day, day_rows in sorted(days.items())
        ],
        "planned_wet_tonnes": ranking.total(rows, "wet_tonnes", 3),
        "unplanned_batches": unplanned,
        "partial": bool(unplanned) or not rows,
    }


def outlet_utilisation(store: Store, plant_code: str, week_start: str) -> dict[str, Any]:
    """Allocated versus weekly capacity for every outlet at a plant."""
    plant = plants.get_plant(store, plant_code)
    rows = _week_allocations(store, str(plant["code"]), week_start)
    outlets = sludge_routes.list_outlets(store, str(plant["code"]))
    entries = []
    for outlet in outlets:
        mine = [row for row in rows if row["outlet_code"] == outlet["code"]]
        allocated = ranking.total(mine, "wet_tonnes", 3)
        capacity = float(outlet["weekly_capacity_wet_tonnes"])
        entries.append(
            {
                "outlet_code": outlet["code"],
                "route": outlet["route"],
                "status": outlet["status"],
                "capacity_wet_tonnes": capacity,
                "allocated_wet_tonnes": allocated,
                "remaining_wet_tonnes": round(capacity - allocated, 3),
                "utilisation_pct": ranking.pct(allocated, capacity),
                "loads": len(mine),
                "cost_cents": sum(int(row["cost_cents"]) for row in mine),
                "co2_kg": ranking.total(mine, "co2_kg", 2),
            }
        )
    entries.sort(key=lambda row: (-(row["utilisation_pct"] or 0), row["outlet_code"]))
    return {
        "plant_code": plant["code"],
        "week_start": week_start,
        "outlets": entries,
        "allocated_wet_tonnes": ranking.total(rows, "wet_tonnes", 3),
        "partial": not outlets,
    }
