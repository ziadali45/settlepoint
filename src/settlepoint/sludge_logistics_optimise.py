"""Placement engine for sludge logistics optimisation runs.

Pure in-memory greedy placement: given a batch slice, feasible
outlets with remaining capacity, vehicles, open loads and daily load
slots, choose the lowest objective score per wet tonne (see
``sludge_logistics_runs`` for the stated heuristic) and apply it.
Persistence, candidate selection and run lifecycle stay in the runs
module; nothing here touches the database.
"""

from __future__ import annotations

from typing import Any

from settlepoint import sludge_logistics, sludge_routes

Row = dict[str, Any]


def score(run: Row, outlet: Row, vehicle: Row, load_wet: float, marginal: bool) -> float:
    """Objective score per wet tonne for one placement option."""
    distance = float(outlet["distance_km"])
    load_cost = sludge_logistics.vehicle_load_cost_cents(vehicle, distance) if marginal else 0
    load_co2 = sludge_logistics.vehicle_load_co2_kg(vehicle, distance) if marginal else 0.0
    # The score only ranks options; billed cents stay exact in price().
    cost_score = float(sludge_routes.unit_cost_cents(outlet)) + load_cost / load_wet
    co2_score = load_co2 / load_wet
    if run["objective"] == "emissions":
        return co2_score
    if run["objective"] == "balanced":
        return cost_score + int(run["carbon_cents_per_kg"]) * co2_score
    return cost_score


def best_option(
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
                value = score(run, outlet, vehicle, load_wet, bool(option["new"]))
                key = (
                    value,
                    str(outlet["code"]),
                    str(vehicle["code"]),
                    option["day"],
                    option["new"],
                )
                if best is None or key < best[0]:
                    best = (key, {**option, "outlet": outlet, "vehicle": vehicle})
    return best[1] if best else None


def apply_option(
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


def share_load_costs(loads: list[Row]) -> None:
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
