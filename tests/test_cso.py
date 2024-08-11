"""CSO profiles, spill assessment and frozen forecasts."""

from __future__ import annotations

import pytest

from settlepoint import cso, cso_reports, network_overflows
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, seed_catchments


def seed_profile(store: Store, code: str = "CSO-NE", catchment: str = "NE") -> dict:
    return cso.create_profile(
        store, ACTOR, code, catchment, 500.0, 100.0, 1000.0, 0.5, 3, receiving_water="River North"
    )


def test_profile_creation_and_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    profile = seed_profile(store)
    assert profile["catchment_code"] == "NE"
    assert profile["plant_code"] == "NORTH"
    assert profile["catchment_area_ha"] == 100.0
    assert profile["live_forecast_code"] is None
    assert profile["partial"] is True
    with pytest.raises(DomainError) as dup:
        seed_profile(store)
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as second:
        seed_profile(store, code="CSO-2")
    assert second.value.code == "conflict"
    with pytest.raises(DomainError) as dwf:
        cso.create_profile(store, ACTOR, "CSO-SW", "SW", 500.0, 500.0, 1000.0, 0.5, 3)
    assert dwf.value.code == "invalid_input"
    with pytest.raises(DomainError) as coeff:
        cso.create_profile(store, ACTOR, "CSO-SW", "SW", 500.0, 100.0, 1000.0, 1.5, 3)
    assert coeff.value.code == "invalid_input"
    with pytest.raises(DomainError) as consent:
        cso.create_profile(store, ACTOR, "CSO-SW", "SW", 500.0, 100.0, 1000.0, 0.5, -1)
    assert consent.value.code == "invalid_input"
    assert [p["code"] for p in cso.list_profiles(store, status="active")] == ["CSO-NE"]
    suspended = cso.set_profile_status(store, ACTOR, "CSO-NE", "suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(DomainError) as again:
        cso.set_profile_status(store, ACTOR, "CSO-NE", "suspended")
    assert again.value.code == "invalid_transition"
    assert cso.set_profile_status(store, ACTOR, "CSO-NE", "active")["status"] == "active"


def test_assessment_arithmetic_and_bands(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    dry = cso.assess_spill(store, "CSO-NE", 0.0, 6.0, 0.0)
    assert dry["predicted_runoff_m3"] == 0.0
    assert dry["predicted_spill_m3"] == 0.0
    assert dry["headroom_m3"] == 3400.0
    assert dry["severity_band"] == "low"
    assert dry["expected_duration_hours"] == 0.0
    moderate = cso.assess_spill(store, "CSO-NE", 5.0, 6.0, 0.5)
    assert moderate["effective_runoff_coefficient"] == 0.5
    assert moderate["predicted_runoff_m3"] == 2500.0
    assert moderate["inflow_m3"] == 3100.0
    assert moderate["capacity_m3"] == 4000.0
    assert moderate["spill_probability_pct"] == pytest.approx(14.2, abs=0.05)
    assert moderate["severity_band"] == "moderate"
    storm = cso.assess_spill(store, "CSO-NE", 20.0, 6.0, 0.5)
    assert storm["predicted_runoff_m3"] == 10000.0
    assert storm["predicted_spill_m3"] == 6600.0
    assert storm["predicted_peak_m3h"] == pytest.approx(3433.3, abs=0.05)
    assert storm["spill_probability_pct"] == pytest.approx(100.0, abs=0.05)
    assert storm["severity_band"] == "severe"
    assert storm["expected_duration_hours"] == pytest.approx(2.25, abs=0.01)
    assert storm["storage_needed_to_avoid_spill_m3"] == 6600.0
    wet = cso.assess_spill(store, "CSO-NE", 5.0, 6.0, 1.0)
    assert wet["effective_runoff_coefficient"] == pytest.approx(0.65, abs=0.001)
    assert wet["predicted_runoff_m3"] == 3250.0
    for band, probability in (("low", 9.9), ("moderate", 10.0), ("high", 35.0), ("severe", 65.0)):
        assert cso.severity_band(probability) == band
    with pytest.raises(DomainError) as wetness:
        cso.assess_spill(store, "CSO-NE", 5.0, 6.0, 1.5)
    assert wetness.value.code == "invalid_input"
    with pytest.raises(DomainError) as uplift:
        cso.assess_spill(store, "CSO-NE", 5.0, 6.0, 0.5, rainfall_uplift_pct=201.0)
    assert uplift.value.code == "invalid_input"


def test_forecast_freezing_and_superseding(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    first = cso.issue_forecast(
        store,
        ACTOR,
        "F1",
        "CSO-NE",
        "2026-07-01T00:00:00Z",
        "2026-07-01T06:00:00Z",
        20.0,
        6.0,
        0.5,
        note="front arriving",
    )
    assert first["status"] == "issued"
    assert first["predicted_spill_m3"] == 6600.0
    assert first["severity_band"] == "severe"
    assert first["lead_hours"] == 6.0
    assert first["catchment_code"] == "NE"
    assert cso.get_profile(store, "CSO-NE")["live_forecast_code"] == "F1"
    second = cso.issue_forecast(
        store, ACTOR, "F2", "CSO-NE", "2026-07-01T03:00:00Z", "2026-07-01T06:00:00Z", 5.0, 6.0, 0.5
    )
    assert second["predicted_spill_m3"] == 0.0
    assert cso.get_forecast(store, "F1")["status"] == "superseded"
    issued = cso_reports.list_forecasts(store, "CSO-NE", "issued")
    assert [f["code"] for f in issued] == ["F2"]
    with pytest.raises(DomainError) as dup:
        cso.issue_forecast(
            store, ACTOR, "F2", "CSO-NE", "2026-07-02T00:00:00Z", "2026-07-02T06:00:00Z", 5.0, 6.0
        )
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as backwards:
        cso.issue_forecast(
            store, ACTOR, "F3", "CSO-NE", "2026-07-02T06:00:00Z", "2026-07-02T00:00:00Z", 5.0, 6.0
        )
    assert backwards.value.code == "invalid_input"
    cso.set_profile_status(store, ACTOR, "CSO-NE", "suspended")
    with pytest.raises(DomainError) as refused:
        cso.issue_forecast(
            store, ACTOR, "F4", "CSO-NE", "2026-07-03T00:00:00Z", "2026-07-03T06:00:00Z", 5.0, 6.0
        )
    assert refused.value.code == "conflict"
    assessed = cso.assess_spill(store, "CSO-NE", 5.0, 6.0)
    assert assessed["partial"] is True


def issue(store: Store, code: str, day: str, rainfall: float) -> dict:
    return cso.issue_forecast(
        store, ACTOR, code, "CSO-NE", f"{day}T00:00:00Z", f"{day}T06:00:00Z", rainfall, 6.0, 0.5
    )


def test_verify_against_overflow_event(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    issue(store, "F1", "2026-07-01", 20.0)
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV1",
        "NE",
        "2026-07-01T08:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=6000.0,
        ended_at="2026-07-01T10:30:00Z",
    )
    verified = cso_reports.verify_forecast(
        store, ACTOR, "F1", "2026-07-02T00:00:00Z", overflow_event_code="OV1"
    )
    assert verified["status"] == "verified"
    assert verified["overflow_event_code"] == "OV1"
    assert verified["actual_spill_m3"] == 6000.0
    assert verified["actual_duration_hours"] == 2.5
    assert verified["spilled"] == 1
    assert verified["spill_error_m3"] == -600.0
    assert verified["outcome"] == "hit"
    assert verified["brier_score"] == pytest.approx(0.0, abs=0.001)
    with pytest.raises(DomainError) as again:
        cso_reports.verify_forecast(
            store,
            ACTOR,
            "F1",
            "2026-07-02T00:00:00Z",
            actual_spill_m3=0.0,
            actual_duration_hours=0.0,
        )
    assert again.value.code == "conflict"
    issue(store, "F2", "2026-07-05", 20.0)
    with pytest.raises(DomainError) as reused:
        cso_reports.verify_forecast(
            store, ACTOR, "F2", "2026-07-06T00:00:00Z", overflow_event_code="OV1"
        )
    assert reused.value.code == "conflict"


def test_verify_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    issue(store, "F1", "2026-07-01", 20.0)
    with pytest.raises(DomainError) as both:
        cso_reports.verify_forecast(
            store,
            ACTOR,
            "F1",
            "2026-07-02T00:00:00Z",
            overflow_event_code="OV1",
            actual_spill_m3=1.0,
        )
    assert both.value.code == "invalid_input"
    with pytest.raises(DomainError) as neither:
        cso_reports.verify_forecast(store, ACTOR, "F1", "2026-07-02T00:00:00Z")
    assert neither.value.code == "invalid_input"
    with pytest.raises(DomainError) as early:
        cso_reports.verify_forecast(
            store,
            ACTOR,
            "F1",
            "2026-07-01T00:00:00Z",
            actual_spill_m3=0.0,
            actual_duration_hours=0.0,
        )
    assert early.value.code == "invalid_input"
    with pytest.raises(DomainError) as zero_duration:
        cso_reports.verify_forecast(
            store,
            ACTOR,
            "F1",
            "2026-07-02T00:00:00Z",
            actual_spill_m3=10.0,
            actual_duration_hours=0.0,
        )
    assert zero_duration.value.code == "invalid_input"
    with pytest.raises(DomainError) as phantom:
        cso_reports.verify_forecast(
            store,
            ACTOR,
            "F1",
            "2026-07-02T00:00:00Z",
            actual_spill_m3=0.0,
            actual_duration_hours=2.0,
        )
    assert phantom.value.code == "invalid_input"
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV-SW",
        "SW",
        "2026-07-01T08:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=100.0,
        ended_at="2026-07-01T09:00:00Z",
    )
    with pytest.raises(DomainError) as wrong_catchment:
        cso_reports.verify_forecast(
            store, ACTOR, "F1", "2026-07-02T00:00:00Z", overflow_event_code="OV-SW"
        )
    assert wrong_catchment.value.code == "conflict"
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV-OPEN",
        "NE",
        "2026-07-01T08:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=100.0,
    )
    with pytest.raises(DomainError) as open_event:
        cso_reports.verify_forecast(
            store, ACTOR, "F1", "2026-07-02T00:00:00Z", overflow_event_code="OV-OPEN"
        )
    assert open_event.value.code == "conflict"
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV-LATE",
        "NE",
        "2026-07-03T08:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=100.0,
        ended_at="2026-07-03T09:00:00Z",
    )
    with pytest.raises(DomainError) as late:
        cso_reports.verify_forecast(
            store, ACTOR, "F1", "2026-07-04T00:00:00Z", overflow_event_code="OV-LATE"
        )
    assert late.value.code == "conflict"


def test_verify_manual_actuals_and_outcomes(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    issue(store, "F1", "2026-07-01", 20.0)
    false_alarm = cso_reports.verify_forecast(
        store, ACTOR, "F1", "2026-07-02T00:00:00Z", actual_spill_m3=0.0, actual_duration_hours=0.0
    )
    assert false_alarm["spilled"] == 0
    assert false_alarm["outcome"] == "false_alarm"
    assert false_alarm["brier_score"] == pytest.approx(1.0, abs=0.001)
    issue(store, "F2", "2026-07-03", 2.0)
    miss = cso_reports.verify_forecast(
        store, ACTOR, "F2", "2026-07-04T00:00:00Z", actual_spill_m3=300.0, actual_duration_hours=1.0
    )
    assert miss["outcome"] == "miss"
    issue(store, "F3", "2026-07-05", 2.0)
    correct = cso_reports.verify_forecast(
        store, ACTOR, "F3", "2026-07-06T00:00:00Z", actual_spill_m3=0.0, actual_duration_hours=0.0
    )
    assert correct["outcome"] == "correct_rejection"


def test_watchlist_and_scenario(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    empty = cso_reports.watchlist(store, 20.0, 6.0, 0.5)
    assert empty["profiles"] == []
    assert empty["highest_risk_profile"] is None
    assert empty["partial"] is True
    seed_profile(store)
    cso.create_profile(store, ACTOR, "CSO-SW", "SW", 500.0, 100.0, 5000.0, 0.5, 3)
    result = cso_reports.watchlist(store, 20.0, 6.0, 0.5, plant_code="NORTH")
    assert [p["profile_code"] for p in result["profiles"]] == ["CSO-NE", "CSO-SW"]
    assert result["highest_risk_profile"] == "CSO-NE"
    assert result["band_counts"]["severe"] == 1
    assert result["total_predicted_spill_m3"] == pytest.approx(6600.0, abs=0.05)
    assert result["partial"] is False
    stored = cso_reports.scenario(store, "CSO-NE", 20.0, 6.0, 0.5, scenario_extra_storage_m3=6600.0)
    assert stored["base"]["predicted_spill_m3"] == 6600.0
    assert stored["scenario"]["predicted_spill_m3"] == 0.0
    assert stored["spill_change_m3"] == -6600.0
    assert stored["avoids_spill"] is True
    transferred = cso_reports.scenario(store, "CSO-NE", 8.0, 6.0, 0.5, scenario_transfer_m3h=100.0)
    assert transferred["base"]["predicted_spill_m3"] == 600.0
    assert transferred["scenario"]["predicted_spill_m3"] == 0.0
    uplifted = cso_reports.scenario(
        store, "CSO-NE", 5.0, 6.0, 0.5, scenario_rainfall_uplift_pct=100.0
    )
    assert uplifted["scenario"]["effective_rainfall_mm"] == 10.0
    assert uplifted["scenario"]["predicted_spill_m3"] == 1600.0
    assert uplifted["probability_change_pct_points"] > 0
    with pytest.raises(DomainError) as empty_scenario:
        cso_reports.scenario(store, "CSO-NE", 5.0, 6.0, 0.5)
    assert empty_scenario.value.code == "invalid_input"


def test_accuracy_and_consent_summary(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_profile(store)
    thin = cso_reports.accuracy(store, "CSO-NE")
    assert thin["verified_forecasts"] == 0
    assert thin["brier_score"] is None
    assert thin["partial"] is True
    issue(store, "F1", "2026-07-01", 20.0)
    cso_reports.verify_forecast(
        store,
        ACTOR,
        "F1",
        "2026-07-02T00:00:00Z",
        actual_spill_m3=6000.0,
        actual_duration_hours=2.5,
    )
    issue(store, "F2", "2026-07-03", 2.0)
    cso_reports.verify_forecast(
        store, ACTOR, "F2", "2026-07-04T00:00:00Z", actual_spill_m3=0.0, actual_duration_hours=0.0
    )
    issue(store, "F3", "2026-07-05", 20.0)
    cso_reports.verify_forecast(
        store, ACTOR, "F3", "2026-07-06T00:00:00Z", actual_spill_m3=0.0, actual_duration_hours=0.0
    )
    accuracy = cso_reports.accuracy(store)
    assert accuracy["verified_forecasts"] == 3
    assert accuracy["outcomes"] == {"hit": 1, "miss": 0, "false_alarm": 1, "correct_rejection": 1}
    assert accuracy["brier_score"] == pytest.approx(0.3333, abs=0.001)
    assert accuracy["volume_bias_m3"] == pytest.approx(-2400.0, abs=0.05)
    assert accuracy["spill_rate_pct"] == pytest.approx(33.3, abs=0.05)
    assert accuracy["partial"] is False
    for index in range(4):
        network_overflows.create_overflow(
            store,
            ACTOR,
            f"OV{index}",
            "NE",
            f"2026-08-0{index + 1}T08:00:00Z",
            "heavy_rainfall",
            estimated_volume_m3=100.0,
            ended_at=f"2026-08-0{index + 1}T09:00:00Z",
        )
    summary = cso_reports.profile_summary(store, "CSO-NE", 2026)
    assert summary["forecasts"] == 3
    assert summary["verified_spills"] == 1
    assert summary["overflow_events"] == 4
    assert summary["overflow_volume_m3"] == 400.0
    assert summary["consent_headroom_spills"] == -1
    assert summary["over_consent"] is True
    assert summary["partial"] is False
    quiet = cso_reports.profile_summary(store, "CSO-NE", 2025)
    assert quiet["forecasts"] == 0
    assert quiet["partial"] is True
    with pytest.raises(DomainError) as bad_year:
        cso_reports.profile_summary(store, "CSO-NE", 1999)
    assert bad_year.value.code == "invalid_input"


def test_profile_refused_for_decommissioned_catchment(
    store: Store, plant: dict[str, object]
) -> None:
    from settlepoint import network

    seed_catchments(store)
    network.create_catchment(store, ACTOR, "OLD", "NORTH", "Old Town", 10.0, 100)
    network.set_catchment_status(store, ACTOR, "OLD", "decommissioned")
    with pytest.raises(DomainError) as refused:
        cso.create_profile(store, ACTOR, "CSO-OLD", "OLD", 500.0, 100.0, 1000.0, 0.5, 3)
    assert refused.value.code == "conflict"
