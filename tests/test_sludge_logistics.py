"""Sludge storage, haul fleet and logistics optimisation runs."""

from __future__ import annotations

from pathlib import Path

import pytest

from settlepoint import (
    plants,
    sludge,
    sludge_logistics,
    sludge_logistics_reports,
    sludge_logistics_runs,
    sludge_logistics_summary,
    sludge_route_delivery,
    sludge_route_plans,
    sludge_routes,
    sludge_vehicles,
    transfer,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner

WEEK = "2026-03-02"  # a Monday


def add_outlet(
    store: Store,
    code: str,
    plant: str = "NORTH",
    *,
    distance: float = 10.0,
    capacity: float = 100.0,
    gate: int = 4000,
    haul: int = 50,
    low: float = 15.0,
    high: float = 40.0,
) -> None:
    sludge_routes.create_outlet(
        store,
        ACTOR,
        code,
        plant,
        f"{code} site",
        "land_application",
        distance,
        capacity,
        gate,
        haul,
        low,
        high,
    )


def add_batch(
    store: Store,
    code: str,
    wet: float,
    *,
    plant: str = "NORTH",
    ds: float = 25.0,
    produced: str = "2026-02-25",
    status: str = "dewatered",
) -> None:
    sludge.create_sludge_batch(store, ACTOR, code, plant, produced, wet, ds)
    if status != "stored":
        sludge.transition_sludge_batch(store, ACTOR, code, status)


def add_vehicle(
    store: Store,
    code: str = "V1",
    *,
    capacity: float = 20.0,
    low: float = 10.0,
    high: float = 40.0,
    fixed: str = "10.00",
    per_km: str = "1.50",
    co2: float = 0.8,
    loads: int = 2,
) -> None:
    sludge_vehicles.create_vehicle(
        store,
        ACTOR,
        code,
        "NORTH",
        f"{code} truck",
        capacity,
        low,
        high,
        fixed_per_load=fixed,
        cost_per_km=per_km,
        co2_kg_per_km=co2,
        max_loads_per_day=loads,
    )


def seed_run(store: Store) -> dict[str, object]:
    add_outlet(store, "LAND")
    add_outlet(store, "COMP", distance=40.0, gate=3000)
    add_vehicle(store)
    add_batch(store, "B1", 30.0, produced="2026-02-24")
    add_batch(store, "B2", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    return sludge_logistics_runs.build_run(store, ACTOR, "RUN1")


def test_storage_levels_status_and_forecast(store: Store, plant: dict[str, object]) -> None:
    unit = sludge_logistics.create_storage(
        store, ACTOR, "SILO1", "NORTH", "Cake silo", "silo", 100.0
    )
    assert unit["fill_pct"] is None
    sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-01", 80.0)
    shown = sludge_logistics.get_storage(store, "SILO1")
    assert shown["fill_pct"] == 80.0
    assert shown["headroom_wet_tonnes"] == 20.0
    with pytest.raises(DomainError) as dup:
        sludge_logistics.record_level(store, ACTOR, "L2", "SILO1", "2026-03-01", 10.0)
    assert dup.value.code == "conflict"
    with pytest.raises(DomainError) as over:
        sludge_logistics.record_level(store, ACTOR, "L3", "SILO1", "2026-03-02", 101.0)
    assert over.value.code == "invalid_input"
    with pytest.raises(DomainError) as retire:
        sludge_logistics.set_storage_status(store, ACTOR, "SILO1", "retired")
    assert retire.value.code == "conflict"
    add_batch(store, "P1", 56.0, produced="2026-02-10", status="stored")
    forecast = sludge_logistics.storage_forecast(store, "NORTH", "2026-03-01", 28)
    assert forecast["daily_production_wet_tonnes"] == 2.0
    assert forecast["days_of_storage"] == 10.0
    assert forecast["full_on"] == "2026-03-11"
    assert forecast["partial"] is False
    empty = sludge_logistics.storage_forecast(store, "NORTH", "2025-01-01", 28)
    assert empty["days_of_storage"] is None
    assert empty["partial"] is True
    assert [row["code"] for row in sludge_logistics.list_storage(store, "NORTH")] == ["SILO1"]
    sludge_logistics.record_level(store, ACTOR, "L4", "SILO1", "2026-03-03", 0.0)
    retired = sludge_logistics.set_storage_status(store, ACTOR, "SILO1", "retired")
    assert retired["status"] == "retired"
    with pytest.raises(DomainError):
        sludge_logistics.record_level(store, ACTOR, "L5", "SILO1", "2026-03-04", 1.0)
    with pytest.raises(DomainError) as actor:
        sludge_logistics.create_storage(store, None, "S2", "NORTH", "x", "tank", 10.0)
    assert actor.value.code == "actor_required"


def test_vehicle_pricing_availability_and_status(store: Store, plant: dict[str, object]) -> None:
    add_vehicle(store)
    vehicle = sludge_vehicles.get_vehicle(store, "V1")
    assert vehicle["fixed_cents_per_load"] == 1000
    assert vehicle["cost_per_km"] == "1.50"
    assert sludge_logistics.vehicle_load_cost_cents(vehicle, 10.0) == 4000
    assert sludge_logistics.vehicle_load_co2_kg(vehicle, 10.0) == 16.0
    assert sludge_logistics.vehicle_ds_reasons(vehicle, 5.0) == ["cake_too_wet_for_vehicle"]
    assert sludge_logistics.vehicle_ds_reasons(vehicle, 25.0) == []
    with pytest.raises(DomainError):
        add_vehicle(store, "VBAD", low=41.0, high=40.0)
    stated = sludge_logistics.set_availability(store, ACTOR, "A1", "V1", WEEK, 1)
    assert stated["loads_available"] == 1
    with pytest.raises(DomainError) as over:
        sludge_logistics.set_availability(store, ACTOR, "A2", "V1", "2026-03-03", 3)
    assert over.value.code == "invalid_input"
    with pytest.raises(DomainError) as dup:
        sludge_logistics.set_availability(store, ACTOR, "A3", "V1", WEEK, 0)
    assert dup.value.code == "conflict"
    rows = sludge_logistics.list_availability(store, "V1", WEEK, "2026-03-08")
    assert [row["code"] for row in rows] == ["A1"]
    slots = sludge_logistics.availability_by_day(store, [vehicle], [WEEK, "2026-03-03"])
    assert slots[("V1", WEEK)] == 1
    assert slots[("V1", "2026-03-03")] == 2
    down = sludge_vehicles.set_vehicle_status(store, ACTOR, "V1", "maintenance")
    assert down["status"] == "maintenance"
    assert sludge_logistics.vehicle_ds_reasons(down, 25.0) == ["vehicle_maintenance"]
    assert [row["code"] for row in sludge_vehicles.list_vehicles(store, "NORTH")] == ["V1"]


def test_run_build_consolidates_and_prices_exactly(store: Store, plant: dict[str, object]) -> None:
    built = seed_run(store)
    assert built["partial"] is False
    assert built["loads"] == 2
    assert built["assigned_wet_tonnes"] == 40.0
    assert built["assigned_dry_tonnes"] == 10.0
    assert built["gate_cents"] == 160000
    assert built["haul_cents"] == 20000
    assert built["vehicle_cents"] == 8000
    assert built["total_cost_cents"] == 188000
    assert built["co2_kg"] == 32.0
    assert built["cost_per_dry_tonne_cents"] == 18800
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    by_batch = {(row["batch_code"], row["load_code"]): row for row in rows}
    assert by_batch[("B1", "RUN1-L01")]["cost_cents"] == 94000
    assert by_batch[("B1", "RUN1-L02")]["vehicle_cents"] == 2000
    assert by_batch[("B2", "RUN1-L02")]["cost_cents"] == 47000
    assert {row["outlet_code"] for row in rows} == {"LAND"}
    assert {row["scheduled_on"] for row in rows} == {WEEK}
    with pytest.raises(DomainError) as again:
        sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    assert again.value.code == "conflict"
    assert [row["code"] for row in sludge_logistics_runs.list_runs(store, "NORTH")] == ["RUN1"]


def test_run_infeasibility_is_explicit(store: Store, plant: dict[str, object]) -> None:
    add_outlet(store, "LAND", capacity=15.0)
    add_vehicle(store)
    add_batch(store, "B1", 40.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    built = sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    assert built["assigned_wet_tonnes"] == 15.0
    assert built["unassigned_wet_tonnes"] == 25.0
    assert built["partial"] is True
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    unassigned = [row for row in rows if row["status"] == "unassigned"]
    assert unassigned[0]["reasons"] == "outlet_capacity_exhausted"
    assert unassigned[0]["outlet_code"] is None


def test_run_ds_bands_and_no_outlet_reasons(store: Store, plant: dict[str, object]) -> None:
    add_outlet(store, "DRYONLY", low=30.0, high=60.0)
    add_vehicle(store, high=20.0)
    add_batch(store, "B1", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    built = sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    assert rows[0]["reasons"] == "cake_too_wet"
    add_outlet(store, "LAND")
    sludge_logistics_runs.create_run(store, ACTOR, "RUN2", WEEK, plant_code="NORTH")
    built2 = sludge_logistics_runs.build_run(store, ACTOR, "RUN2")
    rows2 = built2["assignment_rows"]
    assert isinstance(rows2, list)
    assert rows2[0]["reasons"] == "vehicle_ds_band"


def test_objectives_choose_different_vehicles(store: Store, plant: dict[str, object]) -> None:
    add_outlet(store, "LAND")
    add_vehicle(store, "DIRTY", fixed="0", per_km="0", co2=2.0, loads=1)
    add_vehicle(store, "CLEAN", fixed="50.00", per_km="2.00", co2=0.1, loads=1)
    add_batch(store, "B1", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "COST", WEEK, plant_code="NORTH")
    cost_run = sludge_logistics_runs.build_run(store, ACTOR, "COST")
    sludge_logistics_runs.create_run(
        store, ACTOR, "EMIT", WEEK, objective="emissions", plant_code="NORTH"
    )
    emit_run = sludge_logistics_runs.build_run(store, ACTOR, "EMIT")
    cost_rows = cost_run["assignment_rows"]
    emit_rows = emit_run["assignment_rows"]
    assert isinstance(cost_rows, list) and isinstance(emit_rows, list)
    assert cost_rows[0]["vehicle_code"] == "DIRTY"
    assert emit_rows[0]["vehicle_code"] == "CLEAN"
    assert emit_run["co2_kg"] == 2.0
    with pytest.raises(DomainError) as balanced:
        sludge_logistics_runs.create_run(
            store, ACTOR, "BAL", WEEK, objective="balanced", plant_code="NORTH"
        )
    assert balanced.value.code == "invalid_input"
    sludge_logistics_runs.create_run(
        store,
        ACTOR,
        "BAL",
        WEEK,
        objective="balanced",
        plant_code="NORTH",
        carbon_cents_per_kg=100000,
    )
    bal_run = sludge_logistics_runs.build_run(store, ACTOR, "BAL")
    bal_rows = bal_run["assignment_rows"]
    assert isinstance(bal_rows, list)
    assert bal_rows[0]["vehicle_code"] == "CLEAN"
    compared = sludge_logistics_reports.compare_runs(store, "COST", "EMIT")
    assert compared["cheaper_per_dry_tonne"] == "COST"
    assert compared["cost_difference_cents"] > 0


def test_urgent_storage_window(store: Store, plant: dict[str, object]) -> None:
    sludge_logistics.create_storage(store, ACTOR, "SILO1", "NORTH", "Silo", "silo", 100.0)
    sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-01", 95.0)
    add_outlet(store, "LAND")
    add_vehicle(store)
    sludge_logistics.set_availability(store, ACTOR, "A1", "V1", WEEK, 0)
    sludge_logistics.set_availability(store, ACTOR, "A2", "V1", "2026-03-03", 0)
    add_batch(store, "B1", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    built = sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    assert built["assigned_wet_tonnes"] == 0.0
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    assert rows[0]["reasons"] == "storage_urgent_window"


def test_freeze_delivery_variance_and_reports(store: Store, plant: dict[str, object]) -> None:
    built = seed_run(store)
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    first = str(rows[0]["code"])
    with pytest.raises(DomainError) as draft:
        sludge_logistics_runs.record_delivery(store, ACTOR, first, 19.0, 90000, WEEK)
    assert draft.value.code == "conflict"
    frozen = sludge_logistics_runs.transition_run(store, ACTOR, "RUN1", "frozen")
    assert frozen["status"] == "frozen"
    assert frozen["frozen_at"] is not None
    delivered = sludge_logistics_runs.record_delivery(store, ACTOR, first, 19.0, 90000, WEEK)
    assert delivered["actual_wet_tonnes"] == 19.0
    with pytest.raises(DomainError):
        sludge_logistics_runs.record_delivery(store, ACTOR, first, 19.0, 90000, WEEK)
    with pytest.raises(DomainError) as cancel:
        sludge_logistics_runs.transition_run(store, ACTOR, "RUN1", "cancelled")
    assert cancel.value.code == "conflict"
    variance = sludge_logistics_reports.run_variance(store, "RUN1")
    assert variance["delivered"] == 1
    assert variance["outstanding"] == 2
    assert variance["cost_variance_cents"] == -4000
    assert variance["partial"] is True
    consolidation = sludge_logistics_reports.consolidation(store, "RUN1")
    assert consolidation["load_count"] == 2
    assert consolidation["multi_batch_loads"] == 1
    assert consolidation["fill_pct"] == 100.0
    schedule = sludge_logistics_reports.fleet_schedule(store, WEEK)
    vehicles = schedule["vehicles"]
    assert isinstance(vehicles, list)
    assert vehicles[0]["loads"] == 2
    assert schedule["partial"] is False
    summary = sludge_logistics_summary.logistics_summary(store, "NORTH", WEEK, "2026-03-08")
    assert summary["runs"] == 1
    assert summary["total_cost_cents"] == 188000
    assert summary["delivery_variance_cents"] == -4000
    assert summary["partial"] is False
    trend = sludge_logistics_summary.logistics_trend(store, "NORTH")
    months = trend["months"]
    assert isinstance(months, list)
    assert months[0]["month"] == "2026-03"
    assert trend["total_cost_cents"] == 188000
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    compare = sludge_logistics_summary.compare_logistics(store, WEEK, "2026-03-08")
    assert compare["cheapest_plant"] == "NORTH"
    assert compare["partial"] is True


def test_backhaul_and_watchlist(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    seed_run(store)
    add_outlet(store, "SLAND", plant="SOUTH")
    add_batch(store, "SB1", 10.0, plant="SOUTH", produced="2026-01-20")
    scan = sludge_logistics_reports.backhaul_scan(store, "RUN1")
    assert scan["opportunity_count"] == 2
    opportunities = scan["opportunities"]
    assert isinstance(opportunities, list)
    assert opportunities[0]["batch_code"] == "SB1"
    assert opportunities[0]["separate_vehicle_cents"] == 4000
    assert opportunities[0]["detour_cents"] == 1000
    assert opportunities[0]["saving_cents"] == 3000
    sludge_logistics.create_storage(store, ACTOR, "SILO1", "NORTH", "Silo", "silo", 100.0)
    sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-01", 90.0)
    watch = sludge_logistics_summary.watchlist(store, WEEK)
    assert watch["storage_near_full"] == 1
    assert watch["ageing_batches"] == 1
    assert watch["partial"] is True
    kinds = {entry["kind"] for entry in watch["entries"]}  # type: ignore[union-attr]
    assert "ageing_unassigned_batch" in kinds


def test_run_validation_and_compare(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as monday:
        sludge_logistics_runs.create_run(store, ACTOR, "RUN1", "2026-03-03")
    assert monday.value.code == "invalid_input"
    seed_run(store)
    with pytest.raises(DomainError) as dup:
        sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK)
    assert dup.value.code == "duplicate"
    sludge_logistics_runs.create_run(store, ACTOR, "RUN2", WEEK, plant_code="NORTH")
    with pytest.raises(DomainError) as unbuilt:
        sludge_logistics_runs.transition_run(store, ACTOR, "RUN2", "frozen")
    assert unbuilt.value.code == "conflict"
    cancelled = sludge_logistics_runs.transition_run(store, ACTOR, "RUN2", "cancelled")
    assert cancelled["status"] == "cancelled"
    sludge_logistics_runs.create_run(
        store, ACTOR, "RUN3", WEEK, objective="emissions", plant_code="NORTH"
    )
    sludge_logistics_runs.build_run(store, ACTOR, "RUN3")
    compared = sludge_logistics_reports.compare_runs(store, "RUN1", "RUN3")
    assert compared["cost_difference_cents"] == 0
    assert compared["cheaper_per_dry_tonne"] is None
    with pytest.raises(DomainError):
        sludge_logistics_reports.compare_runs(store, "RUN1", "RUN1")


def test_logistics_edge_cases(store: Store, plant: dict[str, object]) -> None:
    sludge_logistics.create_storage(store, ACTOR, "SILO1", "NORTH", "Silo", "silo", 100.0)
    sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-01", 10.0)
    with pytest.raises(DomainError) as dup_level:
        sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-02", 10.0)
    assert dup_level.value.code == "duplicate"
    add_vehicle(store)
    sludge_vehicles.set_vehicle_status(store, ACTOR, "V1", "retired")
    with pytest.raises(DomainError) as retired:
        sludge_logistics.set_availability(store, ACTOR, "A1", "V1", WEEK, 1)
    assert retired.value.code == "conflict"
    assert sludge_logistics.availability_by_day(store, [], []) == {}
    with pytest.raises(DomainError) as long_code:
        sludge_logistics_runs.create_run(store, ACTOR, "R" * 57, WEEK)
    assert long_code.value.code == "invalid_input"
    with pytest.raises(DomainError) as monday:
        sludge_logistics_reports.fleet_schedule(store, "2026-03-03")
    assert monday.value.code == "invalid_input"
    schedule = sludge_logistics_reports.fleet_schedule(store, WEEK, "V1")
    assert schedule["loads"] == 0


def test_no_vehicle_and_no_slot_reasons(store: Store, plant: dict[str, object]) -> None:
    add_outlet(store, "LAND")
    add_batch(store, "B1", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    built = sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    rows = built["assignment_rows"]
    assert isinstance(rows, list)
    assert rows[0]["reasons"] == "no_available_vehicles"
    add_vehicle(store)
    for offset, day in enumerate(
        ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"]
    ):
        sludge_logistics.set_availability(store, ACTOR, f"A{offset}", "V1", day, 0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN2", WEEK, plant_code="NORTH")
    built2 = sludge_logistics_runs.build_run(store, ACTOR, "RUN2")
    rows2 = built2["assignment_rows"]
    assert isinstance(rows2, list)
    assert rows2[0]["reasons"] == "no_vehicle_capacity"
    sludge_logistics_runs.transition_run(store, ACTOR, "RUN2", "frozen")
    with pytest.raises(DomainError) as rebuild:
        sludge_logistics_runs.build_run(store, ACTOR, "RUN2")
    assert rebuild.value.code == "conflict"
    with pytest.raises(DomainError) as unassigned:
        sludge_logistics_runs.record_delivery(store, ACTOR, str(rows2[0]["code"]), 10.0, 100, WEEK)
    assert unassigned.value.code == "conflict"


def test_delivery_window_and_cheaper_compare(store: Store, plant: dict[str, object]) -> None:
    seed_run(store)
    sludge_logistics_runs.transition_run(store, ACTOR, "RUN1", "frozen")
    run = sludge_logistics_runs.get_run(store, "RUN1")
    rows = run["assignment_rows"]
    assert isinstance(rows, list)
    with pytest.raises(DomainError) as window:
        sludge_logistics_runs.record_delivery(
            store, ACTOR, str(rows[0]["code"]), 10.0, 100, "2026-04-01"
        )
    assert window.value.code == "invalid_input"
    sludge_logistics_runs.create_run(store, ACTOR, "RUN2", "2026-03-09", plant_code="NORTH")
    rebuilt = sludge_logistics_runs.build_run(store, ACTOR, "RUN2")
    assert sorted(rebuilt["excluded_batches"]) == ["B1", "B2"]  # type: ignore[arg-type]
    assert rebuilt["assigned_wet_tonnes"] == 0.0


def test_backhaul_skips_and_shortfall_severity(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    seed_run(store)
    add_batch(store, "SB1", 10.0, plant="SOUTH", ds=45.0)
    add_batch(store, "SB2", 10.0, plant="SOUTH", ds=25.0)
    scan = sludge_logistics_reports.backhaul_scan(store, "RUN1")
    assert scan["opportunity_count"] == 0
    assert scan["partial"] is True
    watch = sludge_logistics_summary.watchlist(store, WEEK)
    shortfalls = [
        entry
        for entry in watch["entries"]  # type: ignore[union-attr]
        if entry["kind"] == "outlet_capacity_shortfall"
    ]
    assert shortfalls[0]["plant_code"] == "SOUTH"
    assert shortfalls[0]["severity"] == "high"


def test_logistics_export_file(store: Store, plant: dict[str, object], tmp_path: Path) -> None:
    seed_run(store)
    target = tmp_path / "export.json"
    result = transfer.write_export(store, target)
    assert target.is_file()
    assert result["counts"]["sludge_logistics_runs"] == 1  # type: ignore[index]
    assert result["counts"]["sludge_logistics_assignments"] == 3  # type: ignore[index]


def test_logistics_watchlist_cli_empty(cli_ok: CliRunner) -> None:
    watch = cli_ok("sludge-logistics", "watchlist", "--as-of", WEEK)
    assert watch["entries"] == []  # type: ignore[index]
    assert watch["partial"] is False  # type: ignore[index]


def test_committed_route_plan_holds_outlet_capacity(store: Store, plant: dict[str, object]) -> None:
    add_outlet(store, "LAND", capacity=30.0)
    add_vehicle(store)
    add_batch(store, "B1", 30.0)
    sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", WEEK)
    sludge_route_plans.build_plan(store, ACTOR, "WK10", ["B1"])
    sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "confirmed")
    add_batch(store, "B2", 10.0)
    sludge_logistics_runs.create_run(store, ACTOR, "RUN1", WEEK, plant_code="NORTH")
    built = sludge_logistics_runs.build_run(store, ACTOR, "RUN1")
    assert built["assigned_wet_tonnes"] == 0.0
    assert built["unassigned_wet_tonnes"] == 40.0


def test_remaining_logistics_edges(store: Store, plant: dict[str, object]) -> None:
    sludge_logistics.create_storage(store, ACTOR, "SILO1", "NORTH", "Silo", "silo", 10.0)
    retired = sludge_logistics.set_storage_status(store, ACTOR, "SILO1", "retired")
    assert retired["status"] == "retired"
    add_vehicle(store, "V9")
    sludge_logistics.set_availability(store, ACTOR, "A1", "V9", WEEK, 1)
    with pytest.raises(DomainError) as dup:
        sludge_logistics.set_availability(store, ACTOR, "A1", "V9", "2026-03-03", 1)
    assert dup.value.code == "duplicate"
    seed_run(store)
    add_batch(store, "LATE", 5.0, produced="2026-03-20")
    add_batch(store, "OPEN", 5.0, produced="2026-03-20", status="stored")
    scan = sludge_logistics_reports.backhaul_scan(store, "RUN1")
    assert scan["opportunity_count"] == 0
    watch = sludge_logistics_summary.watchlist(store, WEEK)
    assert watch["ageing_batches"] == 0
