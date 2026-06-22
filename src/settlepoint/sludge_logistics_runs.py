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

from datetime import timedelta
from typing import Any

from settlepoint import (
    plants,
    ranking,
    sludge,
    sludge_logistics,
    sludge_logistics_optimise,
    sludge_routes,
    sludge_vehicles,
    specs,
)
from settlepoint.errors import conflict, duplicate, invalid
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


def _committed_outlet_wet(store: Store, week_start: str, exclude_run: str) -> dict[str, float]:
    """Wet tonnes already promised to outlets that week.

    Frozen logistics runs and confirmed or completed weekly route
    plans both hold capacity, so the optimiser never double-books an
    outlet against either system.
    """
    frozen = store.query_all(
        "SELECT a.outlet_code, SUM(a.wet_tonnes) AS wet"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " WHERE r.week_start = ? AND r.code != ? AND r.status = 'frozen'"
        " AND a.status = 'assigned' GROUP BY a.outlet_code",
        (week_start, exclude_run),
    )
    planned = store.query_all(
        "SELECT a.outlet_code, SUM(a.wet_tonnes) AS wet"
        " FROM sludge_route_allocations a"
        " JOIN sludge_route_plans p ON p.code = a.plan_code"
        " WHERE p.week_start = ? AND p.status IN ('confirmed', 'completed')"
        " GROUP BY a.outlet_code",
        (week_start,),
    )
    committed: dict[str, float] = {}
    for row in [*frozen, *planned]:
        code = str(row["outlet_code"])
        committed[code] = committed.get(code, 0.0) + float(row["wet"])
    return committed


def frozen_batch_codes(store: Store, exclude_run: str | None = None) -> set[str]:
    """Batches held by undelivered frozen assignments."""
    rows = store.query_all(
        "SELECT DISTINCT a.batch_code FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " WHERE (? IS NULL OR r.code != ?) AND r.status = 'frozen'"
        " AND a.status = 'assigned' AND a.actual_wet_tonnes IS NULL",
        (exclude_run, exclude_run),
    )
    return {str(row["batch_code"]) for row in rows}


def _urgent_plants(store: Store) -> set[str]:
    """Plants whose measured storage is at least 90% full."""
    levels = sludge_logistics.latest_levels(store)
    capacity: dict[str, float] = {}
    held: dict[str, float] = {}
    for unit in sludge_logistics.list_storage(store, status="active"):
        plant = str(unit["plant_code"])
        capacity[plant] = capacity.get(plant, 0.0) + float(unit["capacity_wet_tonnes"])
        level = levels.get(str(unit["code"]))
        if level is not None:
            held[plant] = held.get(plant, 0.0) + float(level["level_wet_tonnes"])
    return {
        plant
        for plant, total in capacity.items()
        if total > 0 and 100.0 * held.get(plant, 0.0) / total >= URGENT_FILL_PCT
    }


def _unassigned_reasons(
    batch: Row,
    feasible: list[Row],
    outlets: list[Row],
    remaining: dict[str, float],
    vehicles: list[Row],
    urgent: bool,
) -> list[str]:
    if not feasible:
        reasons = sorted(
            {reason for outlet in outlets for reason in sludge_routes.feasibility(batch, outlet)}
        )
        return reasons or ["no_active_outlets"]
    if sum(remaining.get(str(outlet["code"]), 0.0) for outlet in feasible) <= 0:
        return ["outlet_capacity_exhausted"]
    if not vehicles:
        return ["no_available_vehicles"]
    if all(
        sludge_logistics.vehicle_ds_reasons(vehicle, float(batch["dry_solids_pct"]))
        for vehicle in vehicles
    ):
        return ["vehicle_ds_band"]
    if urgent:
        return ["storage_urgent_window"]
    return ["no_vehicle_capacity"]


def build_run(store: Store, actor: str | None, code: str) -> Row:
    """Run the greedy optimiser once over a draft run's candidates."""
    actor = require_actor(actor)
    with store.transaction():
        run = store.fetch_code("sludge_logistics_runs", "sludge logistics run", code)
        if run["status"] != "draft":
            raise conflict(f"run is {run['status']}; only a draft can be built")
        if assignments_of(store, str(run["code"])):
            raise conflict("run already built; cancel it and start a new run")
        monday = specs.parse_date(str(run["week_start"]), "week_start")
        days = [(monday + timedelta(days=offset)).isoformat() for offset in range(5)]
        sunday = (monday + timedelta(days=6)).isoformat()
        scope = str(run["plant_code"]) if run["plant_code"] else None
        outlets = sludge_routes.list_outlets(store, scope, status="active")
        committed = _committed_outlet_wet(store, str(run["week_start"]), str(run["code"]))
        remaining = {
            str(outlet["code"]): max(
                0.0,
                float(outlet["weekly_capacity_wet_tonnes"])
                - committed.get(str(outlet["code"]), 0.0),
            )
            for outlet in outlets
        }
        vehicles = sludge_vehicles.list_vehicles(store, status="available")
        slots = sludge_logistics.availability_by_day(store, vehicles, days)
        urgent = _urgent_plants(store)
        frozen = frozen_batch_codes(store, str(run["code"]))
        batches = [
            batch
            for batch in sludge.list_sludge_batches(store, scope)
            if batch["status"] in sludge_routes.ELIGIBLE_BATCH_STATUSES
            and str(batch["produced_on"]) <= sunday
        ]
        excluded = [str(b["code"]) for b in batches if str(b["code"]) in frozen]
        candidates = [b for b in batches if str(b["code"]) not in frozen]
        ranked = []
        for batch in candidates:
            feasible = [o for o in outlets if not sludge_routes.feasibility(batch, o)]
            ranked.append(
                (len(feasible), str(batch["produced_on"]), str(batch["code"]), batch, feasible)
            )
        ranked.sort(key=lambda item: item[:3])
        loads: list[Row] = []
        drafts: list[Row] = []
        for _count, _produced, _code, batch, feasible in ranked:
            left = float(batch["wet_tonnes"])
            allowed = days[:2] if str(batch["plant_code"]) in urgent else days
            while left > 0:
                option = sludge_logistics_optimise.best_option(
                    run, batch, left, feasible, remaining, vehicles, loads, slots, allowed
                )
                if option is None:
                    break
                take = sludge_logistics_optimise.apply_option(
                    run, batch, option, loads, drafts, slots
                )
                outlet_code = str(option["outlet"]["code"])
                remaining[outlet_code] = round(remaining[outlet_code] - take, 6)
                left = round(left - take, 6)
            if left > 0:
                reasons = _unassigned_reasons(
                    batch,
                    feasible,
                    outlets,
                    remaining,
                    vehicles,
                    str(batch["plant_code"]) in urgent,
                )
                drafts.append(
                    {
                        "batch_code": batch["code"],
                        "outlet_code": None,
                        "vehicle_code": None,
                        "load_code": None,
                        "scheduled_on": None,
                        "wet_tonnes": round(left, 3),
                        "dry_tonnes": round(left * float(batch["dry_solids_pct"]) / 100.0, 3),
                        "gate_cents": 0,
                        "haul_cents": 0,
                        "vehicle_cents": 0,
                        "cost_cents": 0,
                        "co2_kg": 0.0,
                        "status": "unassigned",
                        "reasons": ",".join(reasons),
                    }
                )
        sludge_logistics_optimise.share_load_costs(loads)
        now = specs.format_datetime(specs.now_utc())
        for sequence, draft in enumerate(drafts, start=1):
            draft.pop("_ds", None)
            store.insert_row(
                "sludge_logistics_assignments",
                {
                    "code": f"{run['code']}-A{sequence:02d}",
                    "run_code": run["code"],
                    **draft,
                    "actual_wet_tonnes": None,
                    "actual_cost_cents": None,
                    "delivered_on": None,
                    "created_at": now,
                },
            )
        store.execute(
            "UPDATE sludge_logistics_runs SET built_at = ? WHERE code = ?", (now, run["code"])
        )
        store.audit(
            actor,
            "build",
            "sludge_logistics_run",
            str(run["code"]),
            f"loads={len(loads)} rows={len(drafts)}",
        )
    built = get_run(store, str(run["code"]))
    return {**built, "excluded_batches": excluded}


def transition_run(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Freeze a built draft, or cancel a run with no deliveries.

    Freezing is what makes a run's inputs and assignments the record:
    frozen tonnage holds outlet capacity against later runs, and only
    a frozen run takes delivery actuals.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, RUN_STATUSES, "status")
    with store.transaction():
        run = store.fetch_code("sludge_logistics_runs", "sludge logistics run", code)
        specs.require_transition(
            "sludge logistics run", RUN_TRANSITIONS, str(run["status"]), target
        )
        rows = assignments_of(store, str(run["code"]))
        if target == "frozen" and not rows:
            raise conflict("an unbuilt run cannot be frozen; build it first")
        if target == "cancelled" and any(row["actual_wet_tonnes"] is not None for row in rows):
            raise conflict("deliveries are recorded; a partly delivered run cannot cancel")
        frozen_at = (
            specs.format_datetime(specs.now_utc()) if target == "frozen" else run["frozen_at"]
        )
        store.execute(
            "UPDATE sludge_logistics_runs SET status = ?, frozen_at = ? WHERE code = ?",
            (target, frozen_at, run["code"]),
        )
        store.audit(actor, "status", "sludge_logistics_run", str(run["code"]), target)
    return get_run(store, str(run["code"]))


def record_delivery(
    store: Store,
    actor: str | None,
    assignment_code: str,
    actual_wet_tonnes: float,
    actual_cost_cents: int,
    delivered_on: str,
) -> Row:
    """Record one delivered load row against a frozen run."""
    actor = require_actor(actor)
    wet = specs.require_positive(actual_wet_tonnes, "actual_wet_tonnes")
    cost = specs.require_non_negative_int(actual_cost_cents, "actual_cost_cents")
    delivered = specs.parse_date(delivered_on, "delivered_on")
    with store.transaction():
        row = store.fetch_code(
            "sludge_logistics_assignments", "sludge logistics assignment", assignment_code
        )
        run = store.fetch_code(
            "sludge_logistics_runs", "sludge logistics run", str(row["run_code"])
        )
        if run["status"] != "frozen":
            raise conflict(f"run is {run['status']}; deliveries need a frozen run")
        if row["status"] != "assigned":
            raise conflict("an unassigned row cannot be delivered")
        if row["actual_wet_tonnes"] is not None:
            raise conflict("delivery already recorded for this assignment")
        monday = specs.parse_date(str(run["week_start"]), "week_start")
        if delivered < monday or delivered > monday + timedelta(days=13):
            raise invalid("delivered_on", "must fall in the run week or the week after")
        store.execute(
            "UPDATE sludge_logistics_assignments SET actual_wet_tonnes = ?,"
            " actual_cost_cents = ?, delivered_on = ? WHERE code = ?",
            (wet, cost, delivered.isoformat(), row["code"]),
        )
        store.audit(actor, "deliver", "sludge_logistics_assignment", str(row["code"]), str(wet))
    return store.fetch_code(
        "sludge_logistics_assignments", "sludge logistics assignment", assignment_code
    )
