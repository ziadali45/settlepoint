"""Sludge storage, haul fleet and logistics optimisation runs."""

from __future__ import annotations

import pytest

from settlepoint import sludge, sludge_logistics, sludge_logistics_runs, sludge_routes
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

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
    sludge_logistics.create_vehicle(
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
