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
    cost_score = sludge_routes.unit_cost_cents(outlet) + load_cost / load_wet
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
