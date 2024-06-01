"""RDII: catchment daily series, baseline, storm events, R-values."""

from __future__ import annotations

import pytest

from settlepoint import network, rdii, rdii_report
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def catchments(store: Store, plant: dict[str, object]) -> Store:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 50.0, 4000)
    return store


def seed_dry(store: Store, catchment: str, flow: float, start_day: int = 1) -> None:
    for offset in range(9):
        rdii.record_day(store, ACTOR, catchment, f"2026-01-{start_day + offset:02d}", flow, 0.0)


def seed_north_east(store: Store) -> None:
    seed_dry(store, "NE", 1800.0)
    rdii.record_day(store, ACTOR, "NE", "2026-01-10", 2600.0, 10.0, peak_flow_m3d=3900.0)
    rdii.record_day(store, ACTOR, "NE", "2026-01-11", 3400.0, 20.0)
    rdii.record_day(store, ACTOR, "NE", "2026-01-12", 2200.0, 0.0)
    for day in range(28, 32):
        rdii.record_day(store, ACTOR, "NE", f"2026-01-{day}", 1800.0, 0.0)
    rdii.record_day(store, ACTOR, "NE", "2026-02-01", 2000.0, 15.0)
    rdii.record_day(store, ACTOR, "NE", "2026-02-02", 3000.0, 3.0)
    rdii.record_day(store, ACTOR, "NE", "2026-02-03", 2100.0, 0.0)


def seed_south_west(store: Store) -> None:
    seed_dry(store, "SW", 700.0)
    rdii.record_day(store, ACTOR, "SW", "2026-01-10", 800.0, 20.0)
    rdii.record_day(store, ACTOR, "SW", "2026-01-11", 800.0, 0.0)


def test_record_day_classifies_and_peak_factor(catchments: Store) -> None:
    wet = rdii.record_day(catchments, ACTOR, "NE", "2026-01-10", 2600.0, 10.0, 3900.0)
    assert wet["day_type"] == "wet"
    assert wet["peak_factor"] == 1.5
    damp = rdii.record_day(catchments, ACTOR, "NE", "2026-01-11", 1900.0, 1.5)
    assert damp["day_type"] == "damp"
    assert damp["peak_factor"] is None
    dry = rdii.record_day(catchments, ACTOR, "NE", "2026-01-12", 1800.0, 0.2)
    assert dry["day_type"] == "dry"


def test_record_day_refusals(catchments: Store) -> None:
    rdii.record_day(catchments, ACTOR, "NE", "2026-01-10", 1800.0, 0.0)
    with pytest.raises(DomainError) as dup:
        rdii.record_day(catchments, ACTOR, "NE", "2026-01-10", 1800.0, 0.0)
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as peak:
        rdii.record_day(catchments, ACTOR, "NE", "2026-01-11", 1800.0, 0.0, 1000.0)
    assert peak.value.code == "invalid_input"
    with pytest.raises(DomainError) as rain:
        rdii.record_day(catchments, ACTOR, "NE", "2026-01-11", 1800.0, 600.0)
    assert rain.value.code == "invalid_input"
    with pytest.raises(DomainError) as actor:
        rdii.record_day(catchments, None, "NE", "2026-01-11", 1800.0, 0.0)
    assert actor.value.code == "actor_required"
    with pytest.raises(DomainError) as missing:
        rdii.record_day(catchments, ACTOR, "NOPE", "2026-01-11", 1800.0, 0.0)
    assert missing.value.code == "not_found"
    network.set_catchment_status(catchments, ACTOR, "SW", "decommissioned")
    with pytest.raises(DomainError) as closed:
        rdii.record_day(catchments, ACTOR, "SW", "2026-01-11", 700.0, 0.0)
    assert closed.value.code == "conflict"


def test_baseline_excludes_first_day_and_recession(catchments: Store) -> None:
    seed_north_east(catchments)
    report = rdii.baseline_report(catchments, "NE")
    assert report["baseline_m3d"] == 1800.0
    assert report["expected_dwf_m3d"] == 1500.0
    assert report["base_infiltration_m3d"] == 300.0
    assert report["infiltration_share_pct"] == 16.7
    assert report["dry_days"] == 11
    assert report["partial"] is False
    days = rdii.list_days(catchments, "NE", "2026-01-10", "2026-01-12")
    assert [day["excess_m3"] for day in days] == [800.0, 1600.0, 400.0]
    assert [day["day_type"] for day in days] == ["wet", "wet", "dry"]


def test_baseline_partial_without_enough_dry_days(catchments: Store) -> None:
    rdii.record_day(catchments, ACTOR, "SW", "2026-01-01", 700.0, 0.0)
    rdii.record_day(catchments, ACTOR, "SW", "2026-01-02", 720.0, 0.0)
    report = rdii.baseline_report(catchments, "SW")
    assert report["dry_days"] == 1
    assert report["baseline_m3d"] == 720.0
    assert report["partial"] is True
    empty = rdii.baseline_report(catchments, "NE")
    assert empty["baseline_m3d"] is None
    assert empty["partial"] is True


def test_storm_events_r_value_and_lag(catchments: Store) -> None:
    seed_north_east(catchments)
    result = rdii.storm_events(catchments, "NE")
    assert result["baseline_m3d"] == 1800.0
    assert len(result["events"]) == 2
    first, second = result["events"]
    assert first["started_on"] == "2026-01-10"
    assert first["ended_on"] == "2026-01-11"
    assert first["rainfall_mm"] == 30.0
    assert first["rainfall_volume_m3"] == 30000.0
    assert first["rdii_volume_m3"] == 2800.0
    assert first["r_value"] == 0.0933
    assert first["response_lag_days"] == 0
    assert first["recession_included"] is True
    assert second["rainfall_mm"] == 18.0
    assert second["rdii_volume_m3"] == 1700.0
    assert second["r_value"] == 0.0944
    assert second["response_lag_days"] == 1
    assert result["partial"] is False
    filtered = rdii.storm_events(catchments, "NE", min_rain_mm=20.0)
    assert len(filtered["events"]) == 1
    with pytest.raises(DomainError) as threshold:
        rdii.storm_events(catchments, "NE", min_rain_mm=0.0)
    assert threshold.value.code == "invalid_input"


def test_catchment_summary_priority(catchments: Store) -> None:
    seed_north_east(catchments)
    seed_south_west(catchments)
    north = rdii.catchment_summary(catchments, "NE")
    assert north["storm_events"] == 2
    assert north["rdii_volume_m3"] == 4500.0
    assert north["rainfall_volume_m3"] == 48000.0
    assert north["r_value"] == 0.0938
    assert north["worst_event_r_value"] == 0.0944
    assert north["mean_response_lag_days"] == 0.5
    assert north["rehabilitation_priority"] == "high"
    assert north["rehabilitation_flag"] is True
    south = rdii.catchment_summary(catchments, "SW")
    assert south["r_value"] == 0.02
    assert south["rehabilitation_priority"] == "low"
    assert south["rehabilitation_flag"] is False


def test_summary_without_baseline_is_partial(catchments: Store) -> None:
    rdii.record_day(catchments, ACTOR, "NE", "2026-01-10", 3000.0, 25.0)
    events = rdii.storm_events(catchments, "NE")
    assert events["events"] == []
    assert events["reason"] == "no_dry_baseline"
    assert events["partial"] is True
    summary = rdii.catchment_summary(catchments, "NE")
    assert summary["r_value"] is None
    assert summary["rehabilitation_priority"] == "unknown"
    assert summary["partial"] is True


def test_event_at_series_end_is_partial(catchments: Store) -> None:
    seed_dry(catchments, "SW", 700.0)
    rdii.record_day(catchments, ACTOR, "SW", "2026-01-10", 1200.0, 20.0)
    result = rdii.storm_events(catchments, "SW")
    assert len(result["events"]) == 1
    assert result["events"][0]["recession_included"] is False
    assert result["events"][0]["partial"] is True
    assert result["partial"] is True


def test_seasonal_summary(catchments: Store) -> None:
    seed_north_east(catchments)
    for day in range(1, 10):
        rdii.record_day(catchments, ACTOR, "NE", f"2026-07-{day:02d}", 1700.0, 0.0)
    rdii.record_day(catchments, ACTOR, "NE", "2026-07-10", 2100.0, 8.0)
    rdii.record_day(catchments, ACTOR, "NE", "2026-07-11", 1800.0, 0.0)
    result = rdii_report.seasonal_summary(catchments, "NE")
    assert [season["season"] for season in result["seasons"]] == ["winter", "summer"]
    winter, summer = result["seasons"]
    assert winter["rainfall_mm"] == 48.0
    assert winter["excess_volume_m3"] == 3800.0
    assert winter["seasonal_r_value"] == 0.0792
    assert winter["wet_days"] == 4
    assert summer["rainfall_mm"] == 8.0
    assert summer["excess_volume_m3"] == 300.0
    assert result["wettest_season"] == "winter"
    empty = rdii_report.seasonal_summary(catchments, "SW")
    assert empty["seasons"] == []
    assert empty["partial"] is True


def test_rank_catchments_by_r_value(catchments: Store) -> None:
    seed_north_east(catchments)
    seed_south_west(catchments)
    network.create_catchment(catchments, ACTOR, "EA", "NORTH", "East", 80.0, 5000)
    result = rdii_report.rank_catchments(catchments, "NORTH")
    assert [entry["catchment_code"] for entry in result["catchments"]] == ["NE", "SW", "EA"]
    assert [entry["rank"] for entry in result["catchments"]] == [1, 2, 3]
    assert result["rehabilitation_candidates"] == ["NE"]
    assert result["highest_r_catchment"] == "NE"
    assert result["partial"] is True
    scoped = rdii_report.rank_catchments(catchments, "NOPE")
    assert scoped["catchments"] == []
    assert scoped["highest_r_catchment"] is None
    assert scoped["partial"] is True


def test_response_curve_by_storm_size(catchments: Store) -> None:
    seed_north_east(catchments)
    result = rdii_report.response_curve(catchments, "NE")
    assert [band["band"] for band in result["bands"]] == ["medium", "large"]
    medium, large = result["bands"]
    assert medium["events"] == 1
    assert medium["mean_rainfall_mm"] == 18.0
    assert medium["r_value"] == 0.0944
    assert medium["mean_response_lag_days"] == 1.0
    assert large["events"] == 1
    assert large["r_value"] == 0.0933
    assert result["r_rises_with_storm_size"] is False
    assert result["partial"] is False
    empty = rdii_report.response_curve(catchments, "SW")
    assert empty["bands"] == []
    assert empty["partial"] is True
