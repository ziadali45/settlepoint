"""Run-planning inputs for sludge logistics optimisation runs.

These helpers state what a build must respect before placement
starts: outlet capacity already promised to frozen runs and
confirmed route plans, batches held by undelivered frozen
assignments, plants whose storage is urgent enough to force a
Monday-Tuesday window, and the reasons recorded when tonnage
cannot be placed. ``sludge_logistics_runs.build_run`` consumes
them; nothing here writes.
"""

from __future__ import annotations

from typing import Any

from settlepoint import sludge_logistics, sludge_routes, sludge_vehicles
from settlepoint.store import Store

Row = dict[str, Any]
URGENT_FILL_PCT = 90.0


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
        sludge_vehicles.vehicle_ds_reasons(vehicle, float(batch["dry_solids_pct"]))
        for vehicle in vehicles
    ):
        return ["vehicle_ds_band"]
    if urgent:
        return ["storage_urgent_window"]
    return ["no_vehicle_capacity"]
