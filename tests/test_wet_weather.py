"""Wet-weather profiles, assessment, forecasts and accuracy."""

from __future__ import annotations

import pytest

from settlepoint import billing, network, plants, storm_tanks, wet_weather, wet_weather_reports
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


def verify_storm(
    store: Store, code: str, day: str, rain: float, actual_peak: float, actual_rain: float
) -> None:
    wet_weather.issue_forecast(
        store, ACTOR, code, "NORTH", f"{day}T06:00:00Z", f"{day}T18:00:00Z", 10.0, rain
    )
    wet_weather.record_actual(store, ACTOR, code, actual_peak, actual_rain, f"{day}T23:00:00Z")


def test_forecast_accuracy_statistics(store: Store, plant: dict[str, object]) -> None:
    add_profile(store)
    verify_storm(store, "F1", "2026-03-09", 10.0, 1540.0, 11.0)
    verify_storm(store, "F2", "2026-03-16", 20.0, 2160.0, 18.0)
    early = wet_weather_reports.forecast_accuracy(store, "NORTH")
    assert early["verified"] == 2
    assert early["partial"] is True
    verify_storm(store, "F3", "2026-04-06", 5.0, 990.0, 5.5)
    stats = wet_weather_reports.forecast_accuracy(store, "NORTH")
    assert stats["verified"] == 3
    assert stats["mean_bias_m3h"] == -3.3
    assert stats["mean_absolute_error_m3h"] == 156.7
    assert stats["root_mean_square_error_m3h"] == 168.6
    assert stats["mean_absolute_pct_error"] == 10.0
    assert stats["within_20_pct_share"] == 100.0
    assert stats["over_forecasts"] == 1
    assert stats["under_forecasts"] == 2
    assert stats["rainfall_mean_bias_mm"] == -0.17
    assert stats["partial"] is False
    trend = wet_weather_reports.accuracy_trend(store, "NORTH")
    assert [row["month"] for row in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["mean_bias_m3h"] == -50.0


def test_watchlist_ranks_risk_and_names_gaps(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 20000.0)
    add_profile(store)
    wet_weather.issue_forecast(
        store, ACTOR, "F1", "NORTH", "2026-03-09T06:00:00Z", "2026-03-09T18:00:00Z", 10.0, 20.0
    )
    watchlist = wet_weather_reports.readiness_watchlist(store)
    assert [row["plant_code"] for row in watchlist["plants"]] == ["NORTH", "SOUTH"]
    assert watchlist["plants"][0]["risk"] == "urgent_drawdown"
    assert watchlist["plants"][0]["storage_headroom_m3"] == -4900.0
    assert watchlist["plants"][1]["reason"] == "no_profile"
    assert watchlist["at_risk"] == 1
    assert watchlist["partial"] is True


def test_drawdown_plan_spreads_needed_volume(store: Store, plant: dict[str, object]) -> None:
    add_profile(store)
    storm_tanks.create_tank(store, ACTOR, "ST1", "NORTH", "Storm tank", 6000.0, 500.0)
    storm_tanks.record_event(
        store, ACTOR, "EV1", "ST1", "fill", "2026-03-08T10:00:00Z", volume_m3=2000.0
    )
    wet_weather.issue_forecast(
        store, ACTOR, "F1", "NORTH", "2026-03-09T06:00:00Z", "2026-03-09T18:00:00Z", 10.0, 20.0
    )
    plan = wet_weather_reports.drawdown_plan(store, "NORTH")
    assert plan["excess_m3"] == 4900.0
    assert plan["storage_available_m3"] == 4000.0
    assert plan["drawdown_needed_m3"] == 900.0
    assert plan["drawdown_planned_m3"] == 900.0
    assert plan["shortfall_m3"] == 0.0
    assert plan["tanks"][0]["hours"] == 1.8
    assert plan["tanks"][0]["required_rate_m3h"] == 75.0
    assert plan["tanks"][0]["feasible_in_lead"] is True
    assert plan["partial"] is False


def test_plant_summary_counts_spills_and_flow(store: Store, plant: dict[str, object]) -> None:
    add_profile(store)
    verify_storm(store, "F1", "2026-03-09", 10.0, 1540.0, 11.0)
    storm_tanks.create_tank(store, ACTOR, "ST1", "NORTH", "Storm tank", 6000.0, 500.0)
    storm_tanks.record_event(
        store, ACTOR, "EV1", "ST1", "fill", "2026-03-09T10:00:00Z", volume_m3=1000.0
    )
    storm_tanks.record_event(
        store, ACTOR, "EV2", "ST1", "spill", "2026-03-09T12:00:00Z", volume_m3=250.0
    )
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-09", 30000.0, 11.0)
    summary = wet_weather_reports.plant_summary(store, "NORTH")
    assert summary["forecasts_by_status"] == {"verified": 1}
    assert summary["max_predicted_peak_m3h"] == 1400.0
    assert summary["spills"] == 1
    assert summary["spilled_m3"] == 250.0
    assert summary["peak_flow_day_m3"] == 30000.0
    assert summary["partial"] is False


def test_wet_weather_refusal_branches(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 20000.0)
    add_profile(store)
    with pytest.raises(DomainError) as missing:
        wet_weather.profile_for_plant(store, "SOUTH")
    assert missing.value.code == "not_found"
    with pytest.raises(DomainError) as conflict:
        wet_weather.set_profile(store, ACTOR, "WW-NORTH", "SOUTH", 900.0, 300.0, 0.5, 50.0)
    assert conflict.value.code == "conflict"
    with pytest.raises(DomainError):
        wet_weather.assess(store, "NORTH", 10.0, 5.0, 1.5)
    with pytest.raises(DomainError):
        wet_weather_reports.drawdown_plan(store, "NORTH")
    wet_weather.issue_forecast(
        store, ACTOR, "F1", "NORTH", "2026-03-09T06:00:00Z", "2026-03-09T18:00:00Z", 10.0, 20.0
    )
    with pytest.raises(DomainError) as dup:
        wet_weather.issue_forecast(
            store, ACTOR, "F1", "NORTH", "2026-03-09T07:00:00Z", "2026-03-09T18:00:00Z", 10.0, 5.0
        )
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError):
        wet_weather.record_actual(store, ACTOR, "F1", 2000.0, 18.0, "2026-03-09T12:00:00Z")
    wet_weather.set_profile(store, ACTOR, "WW-SOUTH", "SOUTH", 900.0, 300.0, 0.5, 50.0)
    with pytest.raises(DomainError):
        wet_weather_reports.drawdown_plan(store, "SOUTH", "F1")
