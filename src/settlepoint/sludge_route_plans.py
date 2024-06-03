"""Weekly sludge route plans: assignment, delivery and variance.

A plan covers one plant-week (Monday start). Building a plan is a
greedy cheapest-feasible assignment: batches with the fewest
feasible outlets are placed first so a constrained cake is not
stranded by an earlier flexible one, each batch fills outlets in
unit-cost order and splits when an outlet's remaining weekly
capacity runs out. Capacity already promised to other live plans
for the same week is honoured. Deliveries record actual tonnage
and cost against each allocation; variance compares the two.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

_PLAN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("confirmed", "cancelled"),
    "confirmed": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}
_LIVE_PLAN_STATUSES = ("draft", "confirmed", "completed")


def create_plan(
    store: Store, actor: str | None, code: str, plant_code: str, week_start: str
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    if len(code) > 58:
        raise invalid("code", "plan codes leave room for allocation suffixes (58 chars)")
    monday = specs.parse_date(week_start, "week_start")
    if monday.weekday() != 0:
        raise invalid("week_start", "must be a Monday")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("sludge_route_plans", code):
            raise duplicate("sludge route plan", code)
        store.execute(
            "INSERT INTO sludge_route_plans (code, plant_code, week_start, status, created_at)"
            " VALUES (?, ?, ?, 'draft', ?)",
            (code, plant["code"], monday.isoformat(), specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "sludge_route_plan", code, monday.isoformat())
    return get_plan(store, code)


def allocations_of(store: Store, plan_code: str) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT * FROM sludge_route_allocations WHERE plan_code = ?"
        " ORDER BY scheduled_on, outlet_code, code",
        (plan_code,),
    )


def _plan_totals(allocations: list[dict[str, Any]]) -> dict[str, Any]:
    wet = ranking.total(allocations, "wet_tonnes", 3)
    cost = sum(int(row["cost_cents"]) for row in allocations)
    dry = ranking.total(allocations, "dry_tonnes", 3)
    return {
        "allocations": len(allocations),
        "planned_wet_tonnes": wet,
        "planned_dry_tonnes": dry,
        "planned_cost_cents": cost,
        "planned_co2_kg": ranking.total(allocations, "co2_kg", 2),
        "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        "delivered_allocations": sum(
            1 for row in allocations if row["actual_wet_tonnes"] is not None
        ),
    }


def get_plan(store: Store, code: str) -> dict[str, Any]:
    plan = store.fetch_code("sludge_route_plans", "sludge route plan", code)
    rows = allocations_of(store, str(plan["code"]))
    return {**plan, **_plan_totals(rows), "allocation_rows": rows}


def list_plans(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    week_start: str | None = None,
) -> list[dict[str, Any]]:
    monday = specs.parse_date(week_start, "week_start").isoformat() if week_start else None
    rows = store.list_rows(
        "sludge_route_plans",
        "week_start DESC, code",
        {
            **specs.code_status_filters(
                "plant_code", plant_code, "plant", status, specs.SLUDGE_PLAN_STATUSES
            ),
            "week_start": monday,
        },
    )
    return [get_plan(store, str(row["code"])) for row in rows]


def _committed_by_outlet(
    store: Store, plant_code: str, week_start: str, exclude_plan: str
) -> dict[str, float]:
    """Wet tonnes promised to each outlet by other live plans that week."""
    rows = store.query_all(
        "SELECT a.outlet_code, SUM(a.wet_tonnes) AS wet"
        " FROM sludge_route_allocations a"
        " JOIN sludge_route_plans p ON p.code = a.plan_code"
        " WHERE p.plant_code = ? AND p.week_start = ? AND p.code != ?"
        " AND p.status IN ('draft', 'confirmed', 'completed')"
        " GROUP BY a.outlet_code",
        (plant_code, week_start, exclude_plan),
    )
    return {str(row["outlet_code"]): float(row["wet"]) for row in rows}


def _planned_batch_codes(store: Store, exclude_plan: str) -> set[str]:
    rows = store.query_all(
        "SELECT DISTINCT a.batch_code FROM sludge_route_allocations a"
        " JOIN sludge_route_plans p ON p.code = a.plan_code"
        " WHERE p.code != ? AND p.status IN ('draft', 'confirmed', 'completed')",
        (exclude_plan,),
    )
    return {str(row["batch_code"]) for row in rows}
