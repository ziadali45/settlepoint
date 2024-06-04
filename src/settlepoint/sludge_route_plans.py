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

from datetime import date, timedelta
from typing import Any

from settlepoint import plants, ranking, sludge, sludge_routes, specs
from settlepoint.errors import conflict, duplicate, invalid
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


def _candidate_batches(
    store: Store, plan: dict[str, Any], batch_codes: list[str] | None
) -> list[dict[str, Any]]:
    if batch_codes:
        codes = [specs.require_code(code, "batch") for code in batch_codes]
        if len(set(codes)) != len(codes):
            raise invalid("batch", "each batch may be named once")
        return [sludge.get_sludge_batch(store, code) for code in codes]
    return [
        batch
        for batch in sludge.list_sludge_batches(store, str(plan["plant_code"]))
        if batch["status"] in sludge_routes.ELIGIBLE_BATCH_STATUSES
    ]


def build_plan(
    store: Store, actor: str | None, code: str, batch_codes: list[str] | None = None
) -> dict[str, Any]:
    """Assign batches to cheapest feasible outlets within capacity."""
    actor = require_actor(actor)
    with store.transaction():
        plan = store.fetch_code("sludge_route_plans", "sludge route plan", code)
        if plan["status"] != "draft":
            raise conflict(f"plan is {plan['status']}; only a draft can be built")
        if allocations_of(store, str(plan["code"])):
            raise conflict("plan already has allocations; cancel it and start a new plan")
        outlets = sludge_routes.list_outlets(store, str(plan["plant_code"]), status="active")
        committed = _committed_by_outlet(
            store, str(plan["plant_code"]), str(plan["week_start"]), str(plan["code"])
        )
        remaining = {
            str(outlet["code"]): max(
                0.0,
                float(outlet["weekly_capacity_wet_tonnes"])
                - committed.get(str(outlet["code"]), 0.0),
            )
            for outlet in outlets
        }
        already = _planned_batch_codes(store, str(plan["code"]))
        batches = _candidate_batches(store, plan, batch_codes)
        ranked: list[tuple[int, str, str, dict[str, Any], list[dict[str, Any]]]] = []
        unassigned: list[dict[str, Any]] = []
        for batch in batches:
            if batch["plant_code"] != plan["plant_code"]:
                unassigned.append(
                    _unassigned(batch, float(batch["wet_tonnes"]), ["different_plant"])
                )
                continue
            if str(batch["code"]) in already:
                unassigned.append(
                    _unassigned(batch, float(batch["wet_tonnes"]), ["already_planned"])
                )
                continue
            feasible = [
                outlet for outlet in outlets if not sludge_routes.feasibility(batch, outlet)
            ]
            feasible.sort(
                key=lambda outlet: (
                    sludge_routes.unit_cost_cents(outlet),
                    float(outlet["distance_km"]),
                    str(outlet["code"]),
                )
            )
            ranked.append(
                (len(feasible), str(batch["produced_on"]), str(batch["code"]), batch, feasible)
            )
        ranked.sort(key=lambda item: item[:3])
        monday = specs.parse_date(str(plan["week_start"]), "week_start")
        sequence = 0
        for _count, _produced, _code, batch, feasible in ranked:
            left = float(batch["wet_tonnes"])
            for outlet in feasible:
                if left <= 0:
                    break
                room = remaining[str(outlet["code"])]
                if room <= 0:
                    continue
                take = min(left, room)
                sequence += 1
                _insert_allocation(store, plan, batch, outlet, take, monday, sequence, committed)
                remaining[str(outlet["code"])] = room - take
                committed[str(outlet["code"])] = committed.get(str(outlet["code"]), 0.0) + take
                left = round(left - take, 6)
            if left > 0:
                reasons = (
                    ["capacity_exhausted"]
                    if feasible
                    else sorted(
                        {
                            reason
                            for outlet in outlets
                            for reason in sludge_routes.feasibility(batch, outlet)
                        }
                    )
                    or ["no_active_outlets"]
                )
                unassigned.append(_unassigned(batch, left, reasons))
        store.audit(
            actor,
            "build",
            "sludge_route_plan",
            str(plan["code"]),
            f"allocations={sequence} unassigned={len(unassigned)}",
        )
    built = get_plan(store, str(plan["code"]))
    return {**built, "unassigned": unassigned, "partial": bool(unassigned)}


def _unassigned(batch: dict[str, Any], wet_tonnes: float, reasons: list[str]) -> dict[str, Any]:
    return {
        "batch_code": batch["code"],
        "wet_tonnes": round(wet_tonnes, 3),
        "dry_tonnes": round(wet_tonnes * float(batch["dry_solids_pct"]) / 100.0, 3),
        "reasons": reasons,
    }


def _insert_allocation(
    store: Store,
    plan: dict[str, Any],
    batch: dict[str, Any],
    outlet: dict[str, Any],
    wet_tonnes: float,
    monday: date,
    sequence: int,
    committed: dict[str, float],
) -> None:
    priced = sludge_routes.price(outlet, wet_tonnes, float(batch["dry_solids_pct"]))
    capacity = float(outlet["weekly_capacity_wet_tonnes"])
    # Spread deliveries over the working week: the day follows how
    # much of the outlet's weekly capacity earlier loads consumed.
    day_index = min(4, int(committed.get(str(outlet["code"]), 0.0) / (capacity / 5.0)))
    store.execute(
        "INSERT INTO sludge_route_allocations (code, plan_code, batch_code, outlet_code,"
        " scheduled_on, wet_tonnes, dry_tonnes, cost_cents, co2_kg, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            f"{plan['code']}-A{sequence:02d}",
            plan["code"],
            batch["code"],
            outlet["code"],
            (monday + timedelta(days=day_index)).isoformat(),
            priced["wet_tonnes"],
            priced["dry_tonnes"],
            priced["cost_cents"],
            priced["co2_kg"],
            specs.format_datetime(specs.now_utc()),
        ),
    )
