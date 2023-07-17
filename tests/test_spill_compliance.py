"""Spill compliance: duration, dry-weather share, assessment."""

from __future__ import annotations

from settlepoint import network, network_overflows, spill_compliance
from settlepoint.store import Store
from tests.conftest import ACTOR


def _catchment(store: Store) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)


def test_spill_report_green_then_red(store: Store, plant: dict[str, object]) -> None:
    _catchment(store)
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV1",
        "NE",
        "2026-03-01T08:00:00+00:00",
        "heavy_rainfall",
        120.0,
        ended_at="2026-03-01T12:00:00+00:00",
    )
    report = spill_compliance.spill_report(store, "NE")
    assert report["spills"] == 1
    assert report["total_duration_hours"] == 4.0
    assert report["longest_duration_hours"] == 4.0
    assert report["total_volume_m3"] == 120.0
    assert report["dry_weather_spills"] == 0
    assert report["assessment"] == "green"
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV2",
        "NE",
        "2026-03-05T08:00:00+00:00",
        "blockage",
        30.0,
        ended_at="2026-03-05T10:00:00+00:00",
    )
    report = spill_compliance.spill_report(store, "NE")
    assert report["dry_weather_spills"] == 1
    assert report["dry_weather_share_pct"] == 50.0
    assert report["assessment"] == "red"


def test_spill_thresholds_and_open_spill(store: Store, plant: dict[str, object]) -> None:
    _catchment(store)
    network_overflows.create_overflow(
        store, ACTOR, "OV1", "NE", "2026-03-01T08:00:00+00:00", "heavy_rainfall", 10.0
    )
    report = spill_compliance.spill_report(
        store, "NE", max_spills=0, as_of="2026-03-01T20:00:00+00:00"
    )
    assert report["open_spills"] == 1
    assert report["total_duration_hours"] == 12.0
    assert report["count_breach"] is True
    assert report["assessment"] == "amber"
    summary = spill_compliance.network_spill_summary(store)
    assert summary["catchments"] == 1
    assert summary["total_spills"] == 1
