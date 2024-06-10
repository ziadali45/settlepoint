"""Wet-weather profiles, assessment, forecasts and accuracy."""

from __future__ import annotations

import pytest

from settlepoint import network, storm_tanks, wet_weather
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def add_profile(store: Store, area: float | None = 100.0) -> dict[str, object]:
    return wet_weather.set_profile(store, ACTOR, "WW-NORTH", "NORTH", 1000.0, 400.0, 0.5, area)


def test_profile_create_update_and_conflicts(store: Store, plant: dict[str, object]) -> None:
    profile = add_profile(store)
    assert profile["pass_forward_m3h"] == 1000.0
    updated = wet_weather.set_profile(store, ACTOR, "WW-NORTH", "NORTH", 1200.0, 400.0, 0.5, 100.0)
    assert updated["pass_forward_m3h"] == 1200.0
    with pytest.raises(DomainError) as conflict:
        wet_weather.set_profile(store, ACTOR, "OTHER", "NORTH", 900.0, 400.0, 0.5)
    assert conflict.value.code == "conflict"
    with pytest.raises(DomainError):
        wet_weather.set_profile(store, ACTOR, "WW2", "NORTH", 300.0, 400.0, 0.5)
    with pytest.raises(DomainError):
        wet_weather.set_profile(store, ACTOR, "WW3", "NORTH", 900.0, 400.0, 1.5)
    assert [row["code"] for row in wet_weather.list_profiles(store)] == ["WW-NORTH"]


def test_assess_arithmetic_and_recommendations(store: Store, plant: dict[str, object]) -> None:
    add_profile(store)
    storm = wet_weather.assess(store, "NORTH", 20.0, 10.0, 0.5)
    assert storm["effective_runoff_coefficient"] == 0.5
    assert storm["predicted_runoff_m3"] == 10000.0
    assert storm["predicted_peak_m3h"] == 2400.0
    assert storm["excess_m3"] == 4900.0
    assert storm["drawdown_needed_m3"] == 4900.0
    assert storm["recommendation"] == "urgent_drawdown"
    assert storm["partial"] is True
    drizzle = wet_weather.assess(store, "NORTH", 2.0, 10.0, 0.5)
    assert drizzle["predicted_peak_m3h"] == 600.0
    assert drizzle["excess_m3"] == 0.0
    assert drizzle["recommendation"] == "none"
    assert drizzle["headroom_hours_at_peak_excess"] is None
    saturated = wet_weather.assess(store, "NORTH", 20.0, 10.0, 1.0)
    assert saturated["effective_runoff_coefficient"] == 0.65
    assert saturated["predicted_runoff_m3"] == 13000.0


def test_assess_uses_storage_and_catchment_area(store: Store, plant: dict[str, object]) -> None:
    add_profile(store, area=None)
    with pytest.raises(DomainError):
        wet_weather.assess(store, "NORTH", 20.0, 10.0)
    network.create_catchment(store, ACTOR, "C1", "NORTH", "Old town", 60.0)
    network.create_catchment(store, ACTOR, "C2", "NORTH", "New town", 40.0)
    storm_tanks.create_tank(store, ACTOR, "ST1", "NORTH", "Storm tank", 6000.0, 500.0)
    result = wet_weather.assess(store, "NORTH", 20.0, 10.0, 0.5)
    assert result["catchment_area_ha"] == 100.0
    assert result["catchment_area_source"] == "catchments"
    assert result["storage_available_m3"] == 6000.0
    assert result["storage_headroom_m3"] == 1100.0
    assert result["headroom_hours_at_peak_excess"] == 4.29
    assert result["recommendation"] == "monitor"
    assert result["partial"] is False


def test_forecast_issue_supersedes_and_verifies(store: Store, plant: dict[str, object]) -> None:
    add_profile(store)
    first = wet_weather.issue_forecast(
        store, ACTOR, "F1", "NORTH", "2026-03-09T06:00:00Z", "2026-03-09T18:00:00Z", 10.0, 20.0
    )
    assert first["predicted_peak_m3h"] == 2400.0
    assert first["lead_hours"] == 12.0
    assert first["status"] == "issued"
    wet_weather.issue_forecast(
        store, ACTOR, "F2", "NORTH", "2026-03-09T12:00:00Z", "2026-03-09T18:00:00Z", 10.0, 10.0
    )
    assert wet_weather.get_forecast(store, "F1")["status"] == "superseded"
    with pytest.raises(DomainError):
        wet_weather.record_actual(store, ACTOR, "F1", 2000.0, 18.0, "2026-03-10T06:00:00Z")
    verified = wet_weather.record_actual(store, ACTOR, "F2", 1540.0, 11.0, "2026-03-10T06:00:00Z")
    assert verified["status"] == "verified"
    assert verified["predicted_peak_m3h"] == 1400.0
    assert verified["peak_error_m3h"] == 140.0
    assert verified["peak_error_pct"] == 10.0
    with pytest.raises(DomainError):
        wet_weather.issue_forecast(
            store, ACTOR, "F3", "NORTH", "2026-03-10T06:00:00Z", "2026-03-09T18:00:00Z", 10.0, 5.0
        )
