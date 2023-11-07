"""Rainfall response: dry/wet flow split, uplift, correlation, partial data."""

from __future__ import annotations

import pytest

from settlepoint import billing, hydrology, network, network_overflows
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _query(since: str, until: str, threshold: float = 1.0) -> hydrology.RainfallQuery:
    return hydrology.RainfallQuery("NORTH", since, until, threshold)


def _seed(store: Store) -> None:
    # Dry days at 30,000 m3; wet days rise with rainfall.
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 30000.0, 0.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 31000.0, 0.2)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-03", 36000.0, 5.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-04", 43000.0, 15.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-05", 50000.0, 25.0)


def test_rainfall_response_splits_dry_and_wet_days(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    result = hydrology.rainfall_response(store, _query("2026-03-01", "2026-03-05"))
    assert result["dry_days"] == 2
    assert result["wet_days"] == 3
    assert result["dry_mean_flow_m3"] == 30500.0
    assert result["wet_mean_flow_m3"] == 43000.0
    assert result["infiltration_uplift_m3"] == 12500.0
    assert result["infiltration_uplift_pct"] == 40.98
    assert result["total_rainfall_mm"] == 45.2
    assert result["peak_rainfall_mm"] == 25.0
    assert result["over_design_days"] == 2
    assert result["wet_over_design_days"] == 2
    assert result["partial"] is False
    assert result["rainfall_flow_correlation"] is not None
    assert result["rainfall_flow_correlation"] > 0.95


def test_rainfall_response_reports_missing_days_as_partial(
    store: Store, plant: dict[str, object]
) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 30000.0, 0.0)
    result = hydrology.rainfall_response(store, _query("2026-03-01", "2026-03-04"))
    assert result["expected_days"] == 4
    assert result["recorded_days"] == 1
    assert result["missing_days"] == 3
    assert result["partial"] is True
    assert result["wet_mean_flow_m3"] is None
    assert result["infiltration_uplift_m3"] is None
    assert result["rainfall_flow_correlation"] is None


def test_rainfall_response_rejects_bad_period_and_threshold(
    store: Store, plant: dict[str, object]
) -> None:
    with pytest.raises(DomainError) as exc:
        hydrology.rainfall_response(store, _query("2026-03-05", "2026-03-01"))
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        hydrology.rainfall_response(store, _query("2026-03-01", "2026-03-02", -1.0))


def test_overflow_rainfall_classifies_wet_dry_and_unknown(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store)
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    network_overflows.create_overflow(
        store, ACTOR, "OV1", "NE", "2026-03-04T06:00:00Z", "heavy_rainfall", 900.0
    )
    network_overflows.create_overflow(
        store, ACTOR, "OV2", "NE", "2026-03-01T06:00:00Z", "blockage", 120.0
    )
    network_overflows.create_overflow(
        store, ACTOR, "OV3", "NE", "2026-03-09T06:00:00Z", "blockage", 50.0
    )
    result = hydrology.overflow_rainfall(store, _query("2026-03-01", "2026-03-31"))
    assert result["event_count"] == 3
    assert result["by_rainfall_class"]["wet"] == {"events": 1, "volume_m3": 900.0}
    assert result["by_rainfall_class"]["dry"] == {"events": 1, "volume_m3": 120.0}
    assert result["by_rainfall_class"]["unknown"] == {"events": 1, "volume_m3": 50.0}
    assert result["wet_share_pct"] == 33.33
    assert result["total_volume_m3"] == 1070.0
    wet = next(e for e in result["events"] if e["code"] == "OV1")
    assert wet["rainfall_mm"] == 15.0
    # Antecedent: 03-02 (0.2) + 03-03 (5) + 03-04 (15).
    assert wet["antecedent_rainfall_mm"] == 20.2


def test_overflow_rainfall_empty_period(store: Store, plant: dict[str, object]) -> None:
    result = hydrology.overflow_rainfall(store, _query("2026-03-01", "2026-03-31"))
    assert result["event_count"] == 0
    assert result["wet_share_pct"] is None
    assert result["total_volume_m3"] == 0


def test_wet_weather_days_ranked_with_overflow_counts(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store)
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    network_overflows.create_overflow(
        store, ACTOR, "OV1", "NE", "2026-03-05T06:00:00Z", "heavy_rainfall", 900.0
    )
    days = hydrology.wet_weather_days(store, "NORTH", "2026-03-01", "2026-03-05")
    assert [d["reading_date"] for d in days] == ["2026-03-05", "2026-03-04"]
    assert days[0]["rainfall_mm"] == 25.0
    assert days[0]["utilisation_pct"] == 119.05
    assert days[0]["overflow_events"] == 1
    assert days[0]["overflow_volume_m3"] == 900.0
    assert days[1]["overflow_events"] == 0
    assert days[1]["overflow_volume_m3"] == 0


def test_wet_weather_days_validates_limit(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as exc:
        hydrology.wet_weather_days(store, "NORTH", "2026-03-01", "2026-03-05", limit=0)
    assert exc.value.code == "invalid_input"
