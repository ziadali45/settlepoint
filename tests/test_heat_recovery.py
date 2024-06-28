"""Heat recovery: registry, daily balance, effectiveness and outlook."""

from __future__ import annotations

import pytest

from settlepoint import heat_recovery, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def seed_registry(store: Store) -> None:
    heat_recovery.create_source(
        store, ACTOR, "JACKET1", "NORTH", "Jacket circuit", "jacket", 200.0, 80.0
    )
    heat_recovery.create_source(
        store, ACTOR, "EXH1", "NORTH", "Exhaust exchanger", "exhaust", 100.0, 50.0
    )
    heat_recovery.create_sink(
        store, ACTOR, "SLUDGE1", "NORTH", "Sludge feed heating", "sludge_feed", 120.0, priority=1
    )
    heat_recovery.create_sink(
        store, ACTOR, "BLDG1", "NORTH", "Building heat", "building", 80.0, priority=2
    )


def seed_days(store: Store) -> None:
    heat_recovery.record_day(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        5.0,
        jacket_kwh=2000.0,
        exhaust_kwh=1000.0,
        sludge_demand_kwh=2200.0,
        building_demand_kwh=800.0,
    )
    heat_recovery.record_day(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        0.0,
        jacket_kwh=1500.0,
        exhaust_kwh=500.0,
        sludge_demand_kwh=2400.0,
        building_demand_kwh=1000.0,
        boiler_heat_kwh=1000.0,
    )
    heat_recovery.record_day(
        store,
        ACTOR,
        "NORTH",
        "2026-03-03",
        10.0,
        jacket_kwh=3000.0,
        exhaust_kwh=1000.0,
        sludge_demand_kwh=1500.0,
        building_demand_kwh=500.0,
    )


def test_registry_rules(store: Store, plant: dict[str, object]) -> None:
    seed_registry(store)
    assert heat_recovery.get_source(store, "JACKET1")["recoverable_kw"] == 160.0
    assert [s["code"] for s in heat_recovery.list_sinks(store, "NORTH")] == ["SLUDGE1", "BLDG1"]
    with pytest.raises(DomainError) as duplicate:
        heat_recovery.create_source(store, ACTOR, "JACKET1", "NORTH", "Again", "jacket", 10.0, 50.0)
    assert duplicate.value.code == "duplicate"
    with pytest.raises(DomainError, match="must not exceed 100"):
        heat_recovery.create_source(
            store, ACTOR, "SRC2", "NORTH", "Too good", "jacket", 10.0, 101.0
        )
    with pytest.raises(DomainError, match="priority"):
        heat_recovery.create_sink(
            store, ACTOR, "SNK2", "NORTH", "Bad priority", "building", 10.0, priority=9
        )
    with pytest.raises(DomainError, match="kind"):
        heat_recovery.create_sink(store, ACTOR, "SNK2", "NORTH", "Odd sink", "radiator", 10.0)
    assert heat_recovery.set_source_status(store, ACTOR, "EXH1", "standby")["status"] == "standby"
    heat_recovery.set_sink_status(store, ACTOR, "BLDG1", "isolated")
    heat_recovery.set_sink_status(store, ACTOR, "BLDG1", "removed")
    with pytest.raises(DomainError) as transition:
        heat_recovery.set_sink_status(store, ACTOR, "BLDG1", "active")
    assert transition.value.code == "invalid_transition"


def test_daily_balance_verdicts(store: Store, plant: dict[str, object]) -> None:
    seed_registry(store)
    seed_days(store)
    days = {day["read_on"]: day for day in heat_recovery.list_days(store, "NORTH")}
    balanced = days["2026-03-01"]
    assert balanced["recovered_kwh"] == 3000.0
    assert balanced["demand_kwh"] == 3000.0
    assert balanced["effectiveness_pct"] == 100.0
    assert balanced["recoverable_capacity_kwh"] == 5040.0
    assert balanced["balanced"] is True
    cold = days["2026-03-02"]
    assert cold["useful_kwh"] == 2000.0
    assert cold["effectiveness_pct"] == pytest.approx(58.8, abs=0.1)
    assert cold["boiler_topup_needed_kwh"] == 1400.0
    assert cold["boiler_fuel_kwh"] == pytest.approx(1176.5, abs=0.1)
    assert cold["unmet_kwh"] == 400.0
    assert cold["problems"] == ["unmet_heat"]
    mild = days["2026-03-03"]
    assert mild["surplus_kwh"] == 2000.0
    assert mild["problems"] == ["surplus_dumped"]


def test_record_day_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_registry(store)
    with pytest.raises(DomainError, match="recoverable capacity"):
        heat_recovery.record_day(
            store, ACTOR, "NORTH", "2026-03-01", 5.0, jacket_kwh=6000.0, sludge_demand_kwh=6000.0
        )
    with pytest.raises(DomainError, match="boiler heat exceeds"):
        heat_recovery.record_day(
            store, ACTOR, "NORTH", "2026-03-01", 5.0, sludge_demand_kwh=100.0, boiler_heat_kwh=200.0
        )
    with pytest.raises(DomainError, match="ambient_temp_c"):
        heat_recovery.record_day(store, ACTOR, "NORTH", "2026-03-01", -40.0)
    heat_recovery.record_day(
        store, ACTOR, "NORTH", "2026-03-01", 5.0, jacket_kwh=100.0, sludge_demand_kwh=100.0
    )
    with pytest.raises(DomainError) as duplicate:
        heat_recovery.record_day(store, ACTOR, "NORTH", "2026-03-01", 5.0)
    assert duplicate.value.code == "duplicate"
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    unregistered = heat_recovery.record_day(
        store,
        ACTOR,
        "SOUTH",
        "2026-03-01",
        5.0,
        jacket_kwh=100.0,
        sludge_demand_kwh=300.0,
        boiler_heat_kwh=200.0,
    )
    assert unregistered["partial"] is True
    assert unregistered["recoverable_capacity_kwh"] is None
    assert "boiler_dependent" in unregistered["problems"]
    assert "low_effectiveness" in unregistered["problems"]
