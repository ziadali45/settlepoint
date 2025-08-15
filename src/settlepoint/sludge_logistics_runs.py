"""Sludge logistics optimisation runs: assignment, freeze, variance.

The optimiser is a stated, reproducible greedy heuristic, not a
black box. Candidate batches are eligible cake (digested or
dewatered) produced by the run week's Sunday. Batches with the
fewest feasible outlets are placed first so constrained cake is not
stranded, then oldest first. Each placement chooses the outlet and
vehicle load with the lowest objective score per wet tonne: outlet
gate-plus-haul unit cost plus the marginal vehicle load cost spread
over the load, where topping up an existing load to the same outlet
has zero marginal vehicle cost, which is what consolidates loads.
The emissions objective scores marginal round-trip fleet CO2 per wet
tonne instead; the balanced objective adds a stated carbon price in
cents per kilogram to the cost score. Constraints are hard: outlet
weekly capacity net of frozen runs and confirmed route plans, outlet
and vehicle dry-solids bands, vehicle capacity and daily load slots,
and a Monday-Tuesday window for plants whose storage is at least
90% full. Tonnage that cannot be placed is stored as an explicit
unassigned row with reasons, never silently dropped. Vehicle load
cost is shared across a load's rows by wet tonnage in exact cents,
remainder to the largest row, so row costs sum to the load cost.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
OBJECTIVES = ("cost", "emissions", "balanced")
RUN_STATUSES = ("draft", "frozen", "cancelled")
RUN_TRANSITIONS = {"draft": ("frozen", "cancelled"), "frozen": ("cancelled",), "cancelled": ()}
URGENT_FILL_PCT = 90.0


def create_run(
    store: Store,
    actor: str | None,
    code: str,
    week_start: str,
    objective: str = "cost",
    plant_code: str | None = None,
    carbon_cents_per_kg: int = 0,
) -> Row:
    """Open a draft run for one week, optionally scoped to a plant."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    if len(code) > 56:
        raise invalid("code", "run codes leave room for assignment suffixes (56 chars)")
    monday = specs.parse_date(week_start, "week_start")
    if monday.weekday() != 0:
        raise invalid("week_start", "must be a Monday")
    checked_objective = specs.require_choice(objective, OBJECTIVES, "objective")
    carbon = specs.require_non_negative_int(carbon_cents_per_kg, "carbon_cents_per_kg")
    if checked_objective == "balanced" and carbon == 0:
        raise invalid("carbon_cents_per_kg", "balanced objective needs a carbon price")
    with store.transaction():
        plant = plants.get_plant(store, plant_code) if plant_code else None
        if store.exists("sludge_logistics_runs", code):
            raise duplicate("sludge logistics run", code)
        store.insert_row(
            "sludge_logistics_runs",
            {
                "code": code,
                "plant_code": plant["code"] if plant else None,
                "week_start": monday.isoformat(),
                "objective": checked_objective,
                "carbon_cents_per_kg": carbon,
                "status": "draft",
                "built_at": None,
                "frozen_at": None,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "sludge_logistics_run", code, checked_objective)
    return get_run(store, code)


def assignments_of(store: Store, run_code: str) -> list[Row]:
    return store.query_all(
        "SELECT a.*, b.plant_code AS batch_plant_code"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE a.run_code = ? ORDER BY a.status, a.scheduled_on, a.load_code, a.code",
        (run_code,),
    )


def _run_totals(rows: list[Row]) -> Row:
    assigned = [row for row in rows if row["status"] == "assigned"]
    unassigned = [row for row in rows if row["status"] == "unassigned"]
    cost = sum(int(row["cost_cents"]) for row in assigned)
    dry = ranking.total(assigned, "dry_tonnes", 3)
    return {
        "assignments": len(assigned),
        "unassigned_rows": len(unassigned),
        "loads": len({row["load_code"] for row in assigned if row["load_code"]}),
        "assigned_wet_tonnes": ranking.total(assigned, "wet_tonnes", 3),
        "assigned_dry_tonnes": dry,
        "unassigned_wet_tonnes": ranking.total(unassigned, "wet_tonnes", 3),
        "total_cost_cents": cost,
        "gate_cents": sum(int(row["gate_cents"]) for row in assigned),
        "haul_cents": sum(int(row["haul_cents"]) for row in assigned),
        "vehicle_cents": sum(int(row["vehicle_cents"]) for row in assigned),
        "co2_kg": ranking.total(assigned, "co2_kg", 2),
        "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        "delivered_assignments": sum(1 for row in assigned if row["actual_wet_tonnes"] is not None),
        "partial": bool(unassigned),
    }


def get_run(store: Store, code: str) -> Row:
    run = store.fetch_code("sludge_logistics_runs", "sludge logistics run", code)
    rows = assignments_of(store, str(run["code"]))
    return {**run, **_run_totals(rows), "assignment_rows": rows}


def list_runs(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    week_start: str | None = None,
) -> list[Row]:
    monday = specs.parse_date(week_start, "week_start").isoformat() if week_start else None
    rows = store.list_rows(
        "sludge_logistics_runs",
        "week_start DESC, code",
        {
            **specs.code_status_filters("plant_code", plant_code, "plant", status, RUN_STATUSES),
            "week_start": monday,
        },
    )
    return [get_run(store, str(row["code"])) for row in rows]
