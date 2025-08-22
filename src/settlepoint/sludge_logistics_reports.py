"""Reporting over sludge logistics: variance, fleet, backhaul, watchlist.

Every report reads the same frozen assignment rows the optimiser
wrote, so planned and delivered figures cannot drift apart. The
backhaul scan states its saving assumption inline: a return-leg
pickup is charged a quarter of the separate load's vehicle cost as
detour, and the saving is the rest.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import (
    plants,
    queries,
    ranking,
    sludge,
    sludge_logistics,
    sludge_logistics_runs,
    sludge_routes,
    specs,
)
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


def fleet_schedule(store: Store, week_start: str, vehicle_code: str | None = None) -> Row:
    """Loads per vehicle-day that week against stated availability."""
    monday = specs.parse_date(week_start, "week_start")
    if monday.weekday() != 0:
        raise invalid("week_start", "must be a Monday")
    days = [(monday + timedelta(days=offset)).isoformat() for offset in range(7)]
    vehicles = sludge_logistics.list_vehicles(store)
    if vehicle_code:
        wanted = sludge_logistics.get_vehicle(store, vehicle_code)
        vehicles = [v for v in vehicles if v["code"] == wanted["code"]]
    slots = sludge_logistics.availability_by_day(store, vehicles, days)
    rows = store.query_all(
        "SELECT a.vehicle_code, a.scheduled_on, a.load_code, a.wet_tonnes,"
        " a.cost_cents, b.plant_code AS batch_plant_code"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE r.week_start = ? AND r.status IN ('draft', 'frozen')"
        " AND a.status = 'assigned' ORDER BY a.scheduled_on, a.vehicle_code, a.load_code",
        (monday.isoformat(),),
    )
    entries = []
    for vehicle in vehicles:
        mine = [row for row in rows if row["vehicle_code"] == vehicle["code"]]
        day_rows = []
        for day in days:
            loads = {row["load_code"] for row in mine if row["scheduled_on"] == day}
            if loads or slots.get((str(vehicle["code"]), day), 0):
                day_rows.append(
                    {
                        "date": day,
                        "loads": len(loads),
                        "slots": slots.get((str(vehicle["code"]), day), 0),
                        "wet_tonnes": ranking.total(
                            [r for r in mine if r["scheduled_on"] == day], "wet_tonnes", 3
                        ),
                        "plants": sorted(
                            {str(r["batch_plant_code"]) for r in mine if r["scheduled_on"] == day}
                        ),
                    }
                )
        entries.append(
            {
                "vehicle_code": vehicle["code"],
                "plant_code": vehicle["plant_code"],
                "status": vehicle["status"],
                "capacity_wet_tonnes": vehicle["capacity_wet_tonnes"],
                "loads": len({row["load_code"] for row in mine}),
                "wet_tonnes": ranking.total(mine, "wet_tonnes", 3),
                "cost_cents": sum(int(row["cost_cents"]) for row in mine),
                "days": day_rows,
                "overbooked_days": [
                    day["date"] for day in day_rows if int(day["loads"]) > int(day["slots"])
                ],
            }
        )
    return {
        "week_start": monday.isoformat(),
        "vehicles": entries,
        "loads": sum(int(entry["loads"]) for entry in entries),
        "partial": not vehicles or any(entry["overbooked_days"] for entry in entries),
    }


def consolidation(store: Store, run_code: str) -> Row:
    """How full each vehicle load in a run is, and what shares a load."""
    run = sludge_logistics_runs.get_run(store, run_code)
    rows = [row for row in run["assignment_rows"] if row["status"] == "assigned"]
    vehicles = {str(v["code"]): v for v in sludge_logistics.list_vehicles(store)}
    grouped: dict[str, list[Row]] = {}
    for row in rows:
        grouped.setdefault(str(row["load_code"]), []).append(row)
    loads = []
    for load_code, members in sorted(grouped.items()):
        vehicle = vehicles[str(members[0]["vehicle_code"])]
        wet = ranking.total(members, "wet_tonnes", 3)
        capacity = float(vehicle["capacity_wet_tonnes"])
        loads.append(
            {
                "load_code": load_code,
                "vehicle_code": vehicle["code"],
                "outlet_code": members[0]["outlet_code"],
                "scheduled_on": members[0]["scheduled_on"],
                "batches": sorted(str(row["batch_code"]) for row in members),
                "plants": sorted({str(row["batch_plant_code"]) for row in members}),
                "wet_tonnes": wet,
                "capacity_wet_tonnes": capacity,
                "fill_pct": ranking.pct(wet, capacity),
                "cost_cents": sum(int(row["cost_cents"]) for row in members),
            }
        )
    total_wet = ranking.total(loads, "wet_tonnes", 3)
    total_capacity = ranking.total(loads, "capacity_wet_tonnes", 3)
    vehicle_days: dict[tuple[str, str], set[str]] = {}
    for load in loads:
        key = (str(load["vehicle_code"]), str(load["scheduled_on"]))
        vehicle_days.setdefault(key, set()).update(str(p) for p in load["plants"])
    return {
        "run_code": run["code"],
        "loads": loads,
        "load_count": len(loads),
        "multi_batch_loads": sum(1 for load in loads if len(load["batches"]) > 1),
        "low_fill_loads": sum(1 for load in loads if (load["fill_pct"] or 0) < 40),
        "cross_plant_vehicle_days": sum(1 for served in vehicle_days.values() if len(served) > 1),
        "wet_tonnes": total_wet,
        "capacity_wet_tonnes": total_capacity,
        "fill_pct": ranking.pct(total_wet, total_capacity),
        "partial": not loads or bool(run["unassigned_rows"]),
    }


def backhaul_scan(store: Store, run_code: str) -> Row:
    """Return-leg pickups: eligible cake at other plants a load passes.

    For each load in the run, candidate batches are eligible cake at
    a different plant that this run did not assign, which the load's
    vehicle may carry and which has a feasible outlet at its own
    plant. The saving is the separate load's vehicle cost less the
    stated detour share; gate and haul fees are still paid either
    way, so they are not claimed as saving.
    """
    run = sludge_logistics_runs.get_run(store, run_code)
    rows = [row for row in run["assignment_rows"] if row["status"] == "assigned"]
    assigned_batches = {str(row["batch_code"]) for row in rows}
    vehicles = {str(v["code"]): v for v in sludge_logistics.list_vehicles(store)}
    outlets = sludge_routes.list_outlets(store, status="active")
    candidates = [
        batch
        for batch in sludge.list_sludge_batches(store)
        if batch["status"] in sludge_routes.ELIGIBLE_BATCH_STATUSES
        and str(batch["code"]) not in assigned_batches
    ]
    loads: dict[str, Row] = {}
    for row in rows:
        loads.setdefault(
            str(row["load_code"]),
            {
                "vehicle_code": row["vehicle_code"],
                "outlet_code": row["outlet_code"],
                "scheduled_on": row["scheduled_on"],
                "plants": set(),
            },
        )["plants"].add(str(row["batch_plant_code"]))
    opportunities = []
    for load_code, load in sorted(loads.items()):
        vehicle = vehicles[str(load["vehicle_code"])]
        for batch in candidates:
            if str(batch["plant_code"]) in load["plants"]:
                continue
            if sludge_logistics.vehicle_ds_reasons(vehicle, float(batch["dry_solids_pct"])):
                continue
            feasible = [o for o in outlets if not sludge_routes.feasibility(batch, o)]
            if not feasible:
                continue
            outlet = min(feasible, key=lambda o: (sludge_routes.unit_cost_cents(o), str(o["code"])))
            separate = sludge_logistics.vehicle_load_cost_cents(
                vehicle, float(outlet["distance_km"])
            )
            detour = int(separate * BACKHAUL_DETOUR_PCT / 100 + 0.5)
            opportunities.append(
                {
                    "load_code": load_code,
                    "vehicle_code": vehicle["code"],
                    "scheduled_on": load["scheduled_on"],
                    "from_outlet_code": load["outlet_code"],
                    "batch_code": batch["code"],
                    "plant_code": batch["plant_code"],
                    "outlet_code": outlet["code"],
                    "wet_tonnes": round(
                        min(float(batch["wet_tonnes"]), float(vehicle["capacity_wet_tonnes"])), 3
                    ),
                    "separate_vehicle_cents": separate,
                    "detour_cents": detour,
                    "saving_cents": separate - detour,
                }
            )
    opportunities.sort(
        key=lambda row: (-int(row["saving_cents"]), str(row["load_code"]), str(row["batch_code"]))
    )
    return {
        "run_code": run["code"],
        "detour_pct": BACKHAUL_DETOUR_PCT,
        "opportunities": opportunities[:20],
        "opportunity_count": len(opportunities),
        "best_saving_cents": opportunities[0]["saving_cents"] if opportunities else None,
        "partial": not opportunities,
    }


def logistics_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """One plant's logistics over run weeks in a period, plus storage now."""
    plant = plants.get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    totals = store.query_one_required(
        "SELECT COUNT(DISTINCT r.code) AS runs,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.wet_tonnes END), 0)"
        "   AS assigned_wet,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.dry_tonnes END), 0)"
        "   AS assigned_dry,"
        " COALESCE(SUM(CASE WHEN a.status = 'unassigned' THEN a.wet_tonnes END), 0)"
        "   AS unassigned_wet,"
        " COALESCE(SUM(a.cost_cents), 0) AS cost_cents,"
        " COALESCE(SUM(a.co2_kg), 0) AS co2_kg,"
        " COUNT(DISTINCT a.load_code) AS loads,"
        " COALESCE(SUM(CASE WHEN a.actual_wet_tonnes IS NOT NULL"
        "   THEN a.actual_cost_cents - a.cost_cents END), 0) AS variance_cents"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE b.plant_code = ? AND r.week_start >= ? AND r.week_start <= ?"
        " AND r.status IN ('draft', 'frozen')",
        (plant["code"], start, end),
    )
    forecast = sludge_logistics.storage_forecast(store, str(plant["code"]))
    cost = int(totals["cost_cents"])
    dry = round(float(totals["assigned_dry"]), 3)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "runs": int(totals["runs"]),
        "loads": int(totals["loads"]),
        "assigned_wet_tonnes": round(float(totals["assigned_wet"]), 3),
        "assigned_dry_tonnes": dry,
        "unassigned_wet_tonnes": round(float(totals["unassigned_wet"]), 3),
        "total_cost_cents": cost,
        "co2_kg": round(float(totals["co2_kg"]), 2),
        "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        "delivery_variance_cents": int(totals["variance_cents"]),
        "storage_fill_pct": forecast["fill_pct"],
        "days_of_storage": forecast["days_of_storage"],
        "partial": int(totals["runs"]) == 0 or float(totals["unassigned_wet"]) > 0,
    }


def logistics_trend(store: Store, plant_code: str) -> Row:
    """Monthly assigned and unassigned tonnage and cost for one plant."""

    def dress(row: Row) -> Row:
        dry = round(float(row["assigned_dry"]), 3)
        cost = int(row["cost_cents"])
        return {
            "month": row["month"],
            "runs": int(row["runs"]),
            "assigned_wet_tonnes": round(float(row["assigned_wet"]), 3),
            "assigned_dry_tonnes": dry,
            "unassigned_wet_tonnes": round(float(row["unassigned_wet"]), 3),
            "total_cost_cents": cost,
            "co2_kg": round(float(row["co2_kg"]), 2),
            "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        }

    return queries.plant_monthly_trend(
        store,
        plant_code,
        "SELECT substr(r.week_start, 1, 7) AS month, COUNT(DISTINCT r.code) AS runs,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.wet_tonnes END), 0)"
        "   AS assigned_wet,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.dry_tonnes END), 0)"
        "   AS assigned_dry,"
        " COALESCE(SUM(CASE WHEN a.status = 'unassigned' THEN a.wet_tonnes END), 0)"
        "   AS unassigned_wet,"
        " COALESCE(SUM(a.cost_cents), 0) AS cost_cents,"
        " COALESCE(SUM(a.co2_kg), 0) AS co2_kg"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE b.plant_code = ? AND r.status IN ('draft', 'frozen')"
        " GROUP BY month ORDER BY month",
        dress,
        total=("total_cost_cents", "total_cost_cents"),
    )


def compare_logistics(store: Store, since: str, until: str) -> Row:
    """Rank plants by logistics cost per dry tonne over one period."""
    return ranking.compare_plants(
        store,
        since,
        until,
        logistics_summary,
        "cost_per_dry_tonne_cents",
        "cheapest_plant",
        higher_is_better=False,
    )


def watchlist(store: Store, as_of: str | None = None) -> Row:
    """Storage near full, ageing unassigned cake, outlet shortfalls.

    Ageing is eligible cake produced more than fourteen days before
    ``as_of`` with no undelivered frozen assignment. An outlet
    shortfall is a plant whose eligible wet tonnage exceeds the
    summed weekly capacity of its active outlets, before dry-solids
    bands are even considered.
    """
    day = specs.as_of_day(as_of)
    entries: list[Row] = []
    for unit in sludge_logistics.list_storage(store, status="active"):
        fill = unit["fill_pct"]
        if fill is not None and float(fill) >= WATCH_FILL_PCT:
            entries.append(
                {
                    "kind": "storage_near_full",
                    "code": unit["code"],
                    "plant_code": unit["plant_code"],
                    "fill_pct": fill,
                    "headroom_wet_tonnes": unit["headroom_wet_tonnes"],
                    "severity": "high" if float(fill) >= 95 else "watch",
                }
            )
    frozen = store.query_all(
        "SELECT DISTINCT a.batch_code FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " WHERE r.status = 'frozen' AND a.status = 'assigned'"
        " AND a.actual_wet_tonnes IS NULL"
    )
    frozen_codes = {str(row["batch_code"]) for row in frozen}
    eligible_by_plant: dict[str, float] = {}
    for batch in sludge.list_sludge_batches(store):
        if batch["status"] not in sludge_routes.ELIGIBLE_BATCH_STATUSES:
            continue
        plant_code = str(batch["plant_code"])
        eligible_by_plant[plant_code] = eligible_by_plant.get(plant_code, 0.0) + float(
            batch["wet_tonnes"]
        )
        produced = specs.parse_date(str(batch["produced_on"]), "produced_on")
        age = (day - produced).days
        if age > AGEING_DAYS and str(batch["code"]) not in frozen_codes:
            entries.append(
                {
                    "kind": "ageing_unassigned_batch",
                    "code": batch["code"],
                    "plant_code": plant_code,
                    "wet_tonnes": batch["wet_tonnes"],
                    "age_days": age,
                    "severity": "high" if age > 28 else "watch",
                }
            )
    capacity_by_plant: dict[str, float] = {}
    for outlet in sludge_routes.list_outlets(store, status="active"):
        plant_code = str(outlet["plant_code"])
        capacity_by_plant[plant_code] = capacity_by_plant.get(plant_code, 0.0) + float(
            outlet["weekly_capacity_wet_tonnes"]
        )
    for plant_code, eligible in sorted(eligible_by_plant.items()):
        capacity = capacity_by_plant.get(plant_code, 0.0)
        if eligible > capacity:
            entries.append(
                {
                    "kind": "outlet_capacity_shortfall",
                    "code": plant_code,
                    "plant_code": plant_code,
                    "eligible_wet_tonnes": round(eligible, 3),
                    "weekly_capacity_wet_tonnes": round(capacity, 3),
                    "shortfall_wet_tonnes": round(eligible - capacity, 3),
                    "severity": "high" if capacity == 0 else "watch",
                }
            )
    entries.sort(key=lambda row: (row["severity"] != "high", row["kind"], str(row["code"])))
    return {
        "as_of": day.isoformat(),
        "entries": entries,
        "storage_near_full": sum(1 for e in entries if e["kind"] == "storage_near_full"),
        "ageing_batches": sum(1 for e in entries if e["kind"] == "ageing_unassigned_batch"),
        "outlet_shortfalls": sum(1 for e in entries if e["kind"] == "outlet_capacity_shortfall"),
        "partial": bool(entries),
    }
