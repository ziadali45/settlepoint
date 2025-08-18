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

from settlepoint import plants, ranking, sludge, sludge_logistics, sludge_routes, specs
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


def _frozen_batch_codes(store: Store, exclude_run: str) -> set[str]:
    rows = store.query_all(
        "SELECT DISTINCT a.batch_code FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " WHERE r.code != ? AND r.status = 'frozen' AND a.status = 'assigned'"
        " AND a.actual_wet_tonnes IS NULL",
        (exclude_run,),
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


def _score(run: Row, outlet: Row, vehicle: Row, load_wet: float, marginal: bool) -> float:
    """Objective score per wet tonne for one placement option."""
    distance = float(outlet["distance_km"])
    load_cost = sludge_logistics.vehicle_load_cost_cents(vehicle, distance) if marginal else 0
    load_co2 = sludge_logistics.vehicle_load_co2_kg(vehicle, distance) if marginal else 0.0
    cost_score = sludge_routes.unit_cost_cents(outlet) + load_cost / load_wet
    co2_score = load_co2 / load_wet
    if run["objective"] == "emissions":
        return co2_score
    if run["objective"] == "balanced":
        return cost_score + int(run["carbon_cents_per_kg"]) * co2_score
    return cost_score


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


def _best_option(
    run: Row,
    batch: Row,
    left: float,
    feasible: list[Row],
    remaining: dict[str, float],
    vehicles: list[Row],
    loads: list[Row],
    slots: dict[tuple[str, str], int],
    allowed_days: list[str],
) -> Row | None:
    """Cheapest-scoring placement for the next slice of one batch."""
    best: tuple[tuple[float, str, str, str, int], Row] | None = None
    for outlet in feasible:
        room_outlet = remaining.get(str(outlet["code"]), 0.0)
        if room_outlet <= 0:
            continue
        for vehicle in vehicles:
            if sludge_logistics.vehicle_ds_reasons(vehicle, float(batch["dry_solids_pct"])):
                continue
            capacity = float(vehicle["capacity_wet_tonnes"])
            options: list[Row] = []
            for load in loads:
                if (
                    load["outlet"]["code"] == outlet["code"]
                    and load["vehicle"]["code"] == vehicle["code"]
                    and load["day"] in allowed_days
                    and load["wet"] < capacity
                ):
                    take = min(left, room_outlet, capacity - float(load["wet"]))
                    options.append({"load": load, "day": load["day"], "take": take, "new": 0})
            for day in allowed_days:
                if slots.get((str(vehicle["code"]), day), 0) > 0:
                    take = min(left, room_outlet, capacity)
                    options.append({"load": None, "day": day, "take": take, "new": 1})
                    break
            for option in options:
                load_wet = float(option["take"]) + (
                    float(option["load"]["wet"]) if option["load"] else 0.0
                )
                score = _score(run, outlet, vehicle, load_wet, bool(option["new"]))
                key = (
                    score,
                    str(outlet["code"]),
                    str(vehicle["code"]),
                    option["day"],
                    option["new"],
                )
                if best is None or key < best[0]:
                    best = (key, {**option, "outlet": outlet, "vehicle": vehicle})
    return best[1] if best else None


def _apply_option(
    run: Row,
    batch: Row,
    option: Row,
    loads: list[Row],
    drafts: list[Row],
    slots: dict[tuple[str, str], int],
) -> float:
    """Apply one placement, opening a load when the option is new."""
    outlet, vehicle, take = option["outlet"], option["vehicle"], float(option["take"])
    load = option["load"]
    if load is None:
        load = {
            "load_code": f"{run['code']}-L{len(loads) + 1:02d}",
            "vehicle": vehicle,
            "outlet": outlet,
            "day": option["day"],
            "wet": 0.0,
            "rows": [],
        }
        loads.append(load)
        slots[(str(vehicle["code"]), option["day"])] -= 1
    load["wet"] = round(float(load["wet"]) + take, 6)
    existing = next((row for row in load["rows"] if row["batch_code"] == batch["code"]), None)
    if existing is None:
        existing = {
            "batch_code": batch["code"],
            "outlet_code": outlet["code"],
            "vehicle_code": vehicle["code"],
            "load_code": load["load_code"],
            "scheduled_on": load["day"],
            "wet_tonnes": 0.0,
            "status": "assigned",
            "reasons": "",
            "_outlet": outlet,
            "_ds": float(batch["dry_solids_pct"]),
        }
        load["rows"].append(existing)
        drafts.append(existing)
    existing["wet_tonnes"] = round(float(existing["wet_tonnes"]) + take, 6)
    priced = sludge_routes.price(outlet, float(existing["wet_tonnes"]), float(existing["_ds"]))
    existing["dry_tonnes"] = priced["dry_tonnes"]
    existing["gate_cents"] = priced["gate_cents"]
    existing["haul_cents"] = priced["haul_cents"]
    return take


def _share_load_costs(loads: list[Row]) -> None:
    """Share each load's vehicle cost and CO2 across its rows exactly."""
    for load in loads:
        vehicle, outlet = load["vehicle"], load["outlet"]
        distance = float(outlet["distance_km"])
        total_cents = sludge_logistics.vehicle_load_cost_cents(vehicle, distance)
        total_co2 = sludge_logistics.vehicle_load_co2_kg(vehicle, distance)
        rows = load["rows"]
        wet_total = sum(float(row["wet_tonnes"]) for row in rows)
        shared = 0
        for row in rows:
            share = int(total_cents * float(row["wet_tonnes"]) / wet_total)
            row["vehicle_cents"] = share
            shared += share
            row["co2_kg"] = round(total_co2 * float(row["wet_tonnes"]) / wet_total, 2)
        largest = max(rows, key=lambda row: (float(row["wet_tonnes"]), str(row["batch_code"])))
        largest["vehicle_cents"] = int(largest["vehicle_cents"]) + (total_cents - shared)
        co2_gap = round(total_co2 - sum(float(row["co2_kg"]) for row in rows), 2)
        largest["co2_kg"] = round(float(largest["co2_kg"]) + co2_gap, 2)
        for row in rows:
            row["cost_cents"] = (
                int(row["gate_cents"]) + int(row["haul_cents"]) + int(row["vehicle_cents"])
            )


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
        vehicles = sludge_logistics.list_vehicles(store, status="available")
        slots = sludge_logistics.availability_by_day(store, vehicles, days)
        urgent = _urgent_plants(store)
        frozen = _frozen_batch_codes(store, str(run["code"]))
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
                option = _best_option(
                    run, batch, left, feasible, remaining, vehicles, loads, slots, allowed
                )
                if option is None:
                    break
                take = _apply_option(run, batch, option, loads, drafts, slots)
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
        _share_load_costs(loads)
        now = specs.format_datetime(specs.now_utc())
        for sequence, draft in enumerate(drafts, start=1):
            draft.pop("_outlet", None)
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
