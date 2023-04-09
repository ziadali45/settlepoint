"""Rainfall response: dry/wet flow split, uplift, correlation, partial data."""

from __future__ import annotations

import pytest

from settlepoint import billing, hydrology
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed(store: Store) -> None:
    # Dry days at 30,000 m3; wet days rise with rainfall.
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 30000.0, 0.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 31000.0, 0.2)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-03", 36000.0, 5.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-04", 43000.0, 15.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-05", 50000.0, 25.0)


def test_rainfall_response_splits_dry_and_wet_days(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    result = hydrology.rainfall_response(store, "NORTH", "2026-03-01", "2026-03-05")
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
    result = hydrology.rainfall_response(store, "NORTH", "2026-03-01", "2026-03-04")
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
        hydrology.rainfall_response(store, "NORTH", "2026-03-05", "2026-03-01")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        hydrology.rainfall_response(store, "NORTH", "2026-03-01", "2026-03-02", -1.0)
