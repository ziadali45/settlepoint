"""Membrane trains: permeability, fouling and capacity."""

from __future__ import annotations

import pytest

from settlepoint import membrane, membrane_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def train(store: Store, plant: dict[str, object]) -> Store:
    membrane.create_train(store, ACTOR, "MBR1", "NORTH", "Train 1", 10000.0, 20.0, 50.0)
    return store


def test_permeability_temperature_corrected(train: Store) -> None:
    warm = membrane.record_reading(
        train, ACTOR, "MBR1", "2026-03-01", 4800.0, 5400.0, 40.0, temperature_c=20.0
    )
    assert warm["flux_lmh"] == pytest.approx(20.0)
    assert warm["permeability_lmh_per_kpa"] == pytest.approx(0.5)
    assert warm["recovery_pct"] == pytest.approx(88.9)
    cold = membrane.record_reading(
        train, ACTOR, "MBR1", "2026-03-02", 4800.0, 5400.0, 40.0, temperature_c=10.0
    )
    assert cold["corrected_flux_lmh"] > cold["flux_lmh"]
    assert cold["permeability_lmh_per_kpa"] > warm["permeability_lmh_per_kpa"]


def test_problems_named(train: Store) -> None:
    day = membrane.record_reading(
        train, ACTOR, "MBR1", "2026-03-01", 6000.0, 6500.0, 60.0, turbidity_ntu=0.8
    )
    assert day["performing"] is False
    assert "tmp_above_limit" in day["problems"]
    assert "flux_above_design" in day["problems"]
    assert "permeate_turbidity_high" in day["problems"]


def test_permeate_cannot_exceed_feed(train: Store) -> None:
    with pytest.raises(DomainError):
        membrane.record_reading(train, ACTOR, "MBR1", "2026-03-01", 6000.0, 5000.0, 40.0)


def test_clean_recovery_and_summary(train: Store) -> None:
    membrane.record_reading(train, ACTOR, "MBR1", "2026-03-01", 4800.0, 5400.0, 40.0)
    clean = membrane.record_clean(
        train,
        ACTOR,
        "CL1",
        "MBR1",
        "2026-03-05",
        "recovery",
        chemical="citric acid",
        permeability_before=0.4,
        permeability_after=0.52,
        downtime_hours=6.0,
    )
    assert clean["permeability_recovery_pct"] == pytest.approx(30.0)
    summary = membrane_reports.train_summary(train, "MBR1")
    assert summary["days"] == 1
    assert summary["cleans"] == 1
    assert summary["latest_permeability"] == pytest.approx(0.5)


def test_fouling_forecast(train: Store) -> None:
    assert membrane_reports.fouling_forecast(train, "MBR1", 0.3)["partial"] is True
    membrane.record_reading(train, ACTOR, "MBR1", "2026-03-01", 4800.0, 5400.0, 40.0)
    membrane.record_reading(train, ACTOR, "MBR1", "2026-03-11", 4800.0, 5400.0, 50.0)
    forecast = membrane_reports.fouling_forecast(train, "MBR1", 0.3)
    assert forecast["current_permeability"] == pytest.approx(0.4)
    assert forecast["fouling_rate_per_day"] == pytest.approx(-0.01)
    assert forecast["days_to_threshold"] == pytest.approx(10.0)
    assert forecast["already_below_threshold"] is False


def test_compare_and_capacity(train: Store) -> None:
    membrane.create_train(train, ACTOR, "MBR2", "NORTH", "Train 2", 10000.0, 20.0, 50.0)
    membrane.record_reading(train, ACTOR, "MBR1", "2026-03-01", 4800.0, 5400.0, 40.0)
    compared = membrane_reports.compare_trains(train, "NORTH")
    assert compared["best_permeability"] == "MBR1"
    assert compared["partial"] is True
    capacity = membrane_reports.capacity_check(train, "NORTH", 9000.0)
    assert capacity["design_capacity_m3d"] == pytest.approx(9600.0)
    assert capacity["covers_requirement"] is True
    assert membrane_reports.capacity_check(train, "NORTH", 10000.0)["covers_requirement"] is False
