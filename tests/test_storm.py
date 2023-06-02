"""Storm events: lifecycle, intensity bands, spill joins, season split."""

from __future__ import annotations

import pytest

from settlepoint import billing, network, network_overflows, storm
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed_spills(store: Store) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 80.0, 21000)
    network_overflows.create_overflow(
        store, ACTOR, "OV1", "NE", "2026-03-01T06:00:00Z", "heavy_rainfall", 120.0
    )
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV2",
        "SW",
        "2026-03-01T09:30:00Z",
        "capacity_exceeded",
        45.5,
        ended_at="2026-03-01T11:00:00Z",
    )
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV3",
        "NE",
        "2026-03-05T06:00:00Z",
        "blockage",
        10.0,
        ended_at="2026-03-05T07:00:00Z",
    )


def test_intensity_bands_at_boundaries() -> None:
    assert storm.classify_intensity(0.0) == "drizzle"
    assert storm.classify_intensity(0.49) == "drizzle"
    assert storm.classify_intensity(0.5) == "light"
    assert storm.classify_intensity(2.5) == "moderate"
    assert storm.classify_intensity(10.0) == "heavy"
    assert storm.classify_intensity(50.0) == "violent"
    with pytest.raises(DomainError) as excinfo:
        storm.classify_intensity(-0.1)
    assert excinfo.value.code == "invalid_input"


def test_create_ended_storm_derives_duration_and_intensity(
    store: Store, plant: dict[str, object]
) -> None:
    created = storm.create_storm(
        store,
        ACTOR,
        "ST1",
        "NORTH",
        "March deluge",
        "2026-03-01T00:00:00Z",
        ended_at="2026-03-01T12:00:00Z",
        rainfall_mm=30.0,
        peak_flow_m3d=51000.0,
    )
    assert created["status"] == "ended"
    assert created["duration_hours"] == 12.0
    assert created["mean_intensity_mm_h"] == 2.5
    assert created["intensity_class"] == "moderate"


def test_create_rejects_bad_window_and_duplicate(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        storm.create_storm(
            store,
            ACTOR,
            "ST1",
            "NORTH",
            "Backwards",
            "2026-03-02T00:00:00Z",
            ended_at="2026-03-01T00:00:00Z",
        )
    storm.create_storm(store, ACTOR, "ST1", "NORTH", "First", "2026-03-01T00:00:00Z")
    with pytest.raises(DomainError) as excinfo:
        storm.create_storm(store, ACTOR, "ST1", "NORTH", "Again", "2026-03-03T00:00:00Z")
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError):
        storm.create_storm(store, " ", "ST2", "NORTH", "No actor", "2026-03-01T00:00:00Z")


def test_lifecycle_requires_end_time_and_review_order(
    store: Store, plant: dict[str, object]
) -> None:
    storm.create_storm(store, ACTOR, "ST1", "NORTH", "Approaching", "2026-03-01T00:00:00Z")
    active = storm.transition_storm(store, ACTOR, "ST1", "active")
    assert active["duration_hours"] is None
    with pytest.raises(DomainError):
        storm.transition_storm(store, ACTOR, "ST1", "ended")
    with pytest.raises(DomainError) as excinfo:
        storm.transition_storm(store, ACTOR, "ST1", "reviewed", ended_at="2026-03-01T06:00:00Z")
    assert excinfo.value.code == "invalid_transition"
    ended = storm.transition_storm(
        store,
        ACTOR,
        "ST1",
        "ended",
        ended_at="2026-03-01T06:00:00Z",
        rainfall_mm=18.0,
        peak_flow_m3d=47000.0,
    )
    assert ended["mean_intensity_mm_h"] == 3.0
    reviewed = storm.transition_storm(store, ACTOR, "ST1", "reviewed")
    assert reviewed["status"] == "reviewed"
    assert [row["code"] for row in storm.list_storms(store, "NORTH", "reviewed")] == ["ST1"]
    assert storm.list_storms(store, status="forecast") == []


def test_storm_report_joins_spills_and_flow(store: Store, plant: dict[str, object]) -> None:
    _seed_spills(store)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 46000.0, 28.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 43000.0, 4.0)
    storm.create_storm(
        store,
        ACTOR,
        "ST1",
        "NORTH",
        "March deluge",
        "2026-03-01T00:00:00Z",
        ended_at="2026-03-01T18:00:00Z",
        rainfall_mm=30.0,
        peak_flow_m3d=51000.0,
    )
    report = storm.storm_report(store, "ST1")
    assert report["overflow_events"] == 2
    assert report["overflow_volume_m3"] == 165.5
    assert report["overflows_still_open"] == 1
    assert report["catchments_hit"] == 2
    assert report["overflows_by_catchment"][0]["catchment_code"] == "NE"
    assert report["flow_days_recorded"] == 1
    assert report["gauge_rainfall_mm"] == 28.0
    assert report["rainfall_discrepancy_mm"] == 2.0
    assert report["peak_utilisation_pct"] == 121.43
    assert report["exceeded_design_flow"] is True
    assert report["spill_free"] is False


def test_storm_report_spill_free_uses_gauge_peak(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-04-10", 21000.0, 6.0)
    storm.create_storm(
        store,
        ACTOR,
        "ST9",
        "NORTH",
        "April shower",
        "2026-04-10T02:00:00Z",
        ended_at="2026-04-10T05:00:00Z",
        rainfall_mm=6.0,
    )
    report = storm.storm_report(store, "ST9")
    assert report["spill_free"] is True
    assert report["peak_utilisation_pct"] == 50.0
    assert report["exceeded_design_flow"] is False


def test_season_summary_splits_spills_by_storm_window(
    store: Store, plant: dict[str, object]
) -> None:
    _seed_spills(store)
    storm.create_storm(
        store,
        ACTOR,
        "ST1",
        "NORTH",
        "March deluge",
        "2026-03-01T00:00:00Z",
        ended_at="2026-03-01T18:00:00Z",
        rainfall_mm=30.0,
        peak_flow_m3d=51000.0,
    )
    storm.create_storm(store, ACTOR, "ST2", "NORTH", "Next front", "2026-03-20T00:00:00Z")
    summary = storm.storm_season_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["storms"] == 2
    assert summary["total_rainfall_mm"] == 30.0
    assert summary["wettest_storm_mm"] == 30.0
    assert summary["highest_peak_flow_m3d"] == 51000.0
    assert summary["unfinished_storms"] == 1
    assert summary["overflow_events"] == 3
    assert summary["overflows_during_storms"] == 2
    assert summary["overflows_outside_storms"] == 1
    assert summary["volume_during_storms_m3"] == 165.5
    assert summary["dry_weather_spill_share_pct"] == 33.33
    empty = storm.storm_season_summary(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["storms"] == 0
    assert empty["dry_weather_spill_share_pct"] == 0.0
    with pytest.raises(DomainError):
        storm.storm_season_summary(store, "NORTH", "2026-03-31", "2026-03-01")
