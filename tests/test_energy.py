"""Energy meters: kind/unit pairing and exact tariff arithmetic."""

from __future__ import annotations

import pytest

from settlepoint import billing, energy, energy_tariffs, specs
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_create_meter_sets_unit_from_kind(store: Store, plant: dict[str, object]) -> None:
    tariff = specs.parse_tariff_millicents("0.125", "tariff")
    meter = energy.create_meter(
        store, ACTOR, "ELEC1", "NORTH", "Main incomer", "electricity", tariff
    )
    assert meter["unit"] == "kWh"
    assert meter["tariff_millicents_per_unit"] == 12500
    assert meter["tariff_usd_per_unit"] == 0.125
    gas = energy.create_meter(store, ACTOR, "GAS1", "NORTH", "Boiler gas", "natural_gas")
    assert gas["unit"] == "m3"


def test_meter_validation(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        energy.create_meter(store, ACTOR, "X1", "NORTH", "Steam", "steam")
    with pytest.raises(DomainError) as excinfo:
        energy.create_meter(store, ACTOR, "X1", "GHOST", "Main", "electricity")
    assert excinfo.value.code == "not_found"
    with pytest.raises(DomainError):
        energy.create_meter(store, ACTOR, "X1", "NORTH", "Main", "electricity", -5)
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Main", "electricity")
    with pytest.raises(DomainError) as excinfo:
        energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Again", "electricity")
    assert excinfo.value.code == "duplicate"


def test_list_meters_filters_and_totals(store: Store, plant: dict[str, object]) -> None:
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Main", "electricity", 12500)
    energy.create_meter(store, ACTOR, "GAS1", "NORTH", "Boiler", "natural_gas", 40000)
    meters = energy.list_meters(store, "NORTH")
    assert [row["code"] for row in meters] == ["ELEC1", "GAS1"]
    assert meters[0]["readings"] == 0
    assert meters[0]["total_consumption"] == 0
    electric = energy.list_meters(store, kind="electricity")
    assert [row["code"] for row in electric] == ["ELEC1"]


def test_reading_cost_rounds_half_up() -> None:
    # 100 kWh at $0.125/kWh = $12.50 exactly.
    assert energy.reading_cost_cents(100.0, 12500) == 1250
    # 1 kWh at $0.125 = 12.5 cents, half-up to 13.
    assert energy.reading_cost_cents(1.0, 12500) == 13
    # 3 kWh at $0.125 = 37.5 cents, half-up to 38.
    assert energy.reading_cost_cents(3.0, 12500) == 38
    assert energy.reading_cost_cents(0.0, 12500) == 0
    assert energy.reading_cost_cents(100.0, 0) == 0


@pytest.fixture()
def meter(store: Store, plant: dict[str, object]) -> dict[str, object]:
    return energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Main", "electricity", 12500)


def test_record_and_list_readings(store: Store, meter: dict[str, object]) -> None:
    reading = energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 12000.0)
    assert reading["cost_cents"] == 150000
    assert reading["unit"] == "kWh"
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-02", 11000.0)
    rows = energy.list_readings(store, "ELEC1")
    assert [row["reading_date"] for row in rows] == ["2026-03-01", "2026-03-02"]
    march = energy.list_readings(store, "ELEC1", since="2026-03-02", until="2026-03-31")
    assert len(march) == 1
    totals = energy.list_meters(store, "NORTH")[0]
    assert totals["readings"] == 2
    assert totals["total_consumption"] == 23000.0
    assert totals["total_cost_cents"] == 150000 + 137500


def test_reading_validation(store: Store, meter: dict[str, object]) -> None:
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 100.0)
    with pytest.raises(DomainError) as excinfo:
        energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 100.0)
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError):
        energy.record_reading(store, ACTOR, "ELEC1", "2026-03-02", -1.0)
    with pytest.raises(DomainError) as excinfo:
        energy.record_reading(store, ACTOR, "GHOST", "2026-03-02", 100.0)
    assert excinfo.value.code == "not_found"
    with pytest.raises(DomainError):
        energy.list_readings(store, "ELEC1", since="2026-03-31", until="2026-03-01")


def test_energy_summary_intensity(store: Store, meter: dict[str, object]) -> None:
    energy.create_meter(store, ACTOR, "GAS1", "NORTH", "Boiler", "natural_gas", 40000)
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 12000.0)
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-02", 11000.0)
    energy.record_reading(store, ACTOR, "GAS1", "2026-03-01", 500.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 40000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 38000.0)
    summary = energy.energy_summary(store, "NORTH", "2026-03-01", "2026-03-02")
    assert summary["electricity_kwh"] == 23000.0
    assert summary["total_flow_m3"] == 78000.0
    assert summary["kwh_per_m3"] == round(23000.0 / 78000.0, 4)
    assert summary["partial"] is False
    kinds = {row["kind"]: row for row in summary["by_kind"]}
    assert kinds["natural_gas"]["consumption"] == 500.0
    assert summary["total_cost_cents"] == 287500 + 20000


def test_energy_summary_partial_flow_flagged(store: Store, meter: dict[str, object]) -> None:
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 12000.0)
    summary = energy.energy_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["partial"] is True
    assert summary["recorded_flow_days"] == 0
    assert summary["expected_flow_days"] == 31
    assert summary["kwh_per_m3"] is None
    with pytest.raises(DomainError):
        energy.energy_summary(store, "NORTH", "2026-03-31", "2026-03-01")


def test_tariff_period_prices_readings_in_its_window(
    store: Store, meter: dict[str, object]
) -> None:
    # Base tariff is $0.125/kWh; April is priced at $0.20/kWh.
    energy_tariffs.create_tariff_period(
        store, ACTOR, "TP1", "ELEC1", "2026-04-01", 20000, "2026-04-30"
    )
    march = energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 1000.0)
    assert march["cost_cents"] == 12500
    april = energy.record_reading(store, ACTOR, "ELEC1", "2026-04-15", 1000.0)
    assert april["tariff_millicents_per_unit"] == 20000
    assert april["cost_cents"] == 20000
    periods = energy_tariffs.list_tariff_periods(store, "ELEC1")
    assert periods[0]["tariff_usd_per_unit"] == 0.2
    with pytest.raises(DomainError) as exc:
        energy_tariffs.create_tariff_period(store, ACTOR, "TP2", "ELEC1", "2026-04-15", 21000)
    assert exc.value.code == "conflict"


def test_net_energy_balance(store: Store, meter: dict[str, object]) -> None:
    energy.create_meter(store, ACTOR, "SOL1", "NORTH", "Roof solar", "solar", 0)
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 10000.0)
    energy.record_reading(store, ACTOR, "SOL1", "2026-03-01", 2500.0)
    balance = energy_tariffs.net_energy_balance(store, "NORTH", "2026-03-01", "2026-03-31")
    assert balance["import_kwh"] == 10000.0
    assert balance["solar_generation_kwh"] == 2500.0
    assert balance["net_import_kwh"] == 7500.0
    assert balance["self_sufficiency_pct"] == 20.0
    assert balance["exporter"] is False
