"""Hydraulics: Manning capacity, catchment bottleneck, plant headroom."""

from __future__ import annotations

import math

import pytest

from settlepoint import billing, hydraulics, network, network_assets, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_manning_full_bore_known_pipe() -> None:
    result = hydraulics.manning_full_bore(300, 1.0, 0.013)
    # A = pi*0.3^2/4 = 0.0707 m2, R = 0.075 m, S = 0.01.
    expected_velocity = (1 / 0.013) * 0.075 ** (2 / 3) * math.sqrt(0.01)
    assert result["velocity_ms"] == pytest.approx(expected_velocity, abs=0.001)
    assert result["capacity_l_s"] == pytest.approx(expected_velocity * 0.0706858 * 1000, abs=0.1)
    assert result["capacity_m3d"] == pytest.approx(result["capacity_l_s"] * 86.4, abs=1.0)
    smoother = hydraulics.manning_full_bore(300, 1.0, 0.009)
    assert smoother["capacity_m3d"] > result["capacity_m3d"]
    with pytest.raises(DomainError):
        hydraulics.manning_full_bore(300, 0.0, 0.013)
    with pytest.raises(DomainError):
        hydraulics.manning_full_bore(0, 1.0, 0.013)


def _network(store: Store) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
    network_assets.create_manhole(store, ACTOR, "MH3", "NE", 3.6, 51.2, 47.6)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 225, 80.0, "pvc")


def test_pipe_and_catchment_capacity(store: Store, plant: dict[str, object]) -> None:
    _network(store)
    pipe = hydraulics.pipe_capacity(store, "P1")
    assert pipe["gradient_pct"] == 1.0
    assert pipe["roughness_n"] == 0.013
    assert pipe["self_cleansing"] is True
    catchment = hydraulics.catchment_capacity(store, "NE")
    assert catchment["average_dwf_m3d"] == 6300.0
    assert catchment["peak_dwf_m3d"] == 18900.0
    assert catchment["in_service_pipes"] == 2
    assert catchment["bottleneck_pipe"] in ("P1", "P2")
    assert catchment["surcharged_at_peak_dwf"] is True
    assert catchment["partial"] is False


def test_plant_headroom_from_recorded_flow(store: Store, plant: dict[str, object]) -> None:
    plants.create_unit(store, ACTOR, "AER1", "NORTH", "Aeration", "aeration_basin", 30000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 20000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 22000.0)
    result = hydraulics.plant_headroom(store, "NORTH", growth_pct_per_year=10.0, horizon_years=5)
    assert result["basis"] == "recorded_flow"
    assert result["current_flow_m3d"] == 21000.0
    assert result["effective_capacity_m3d"] == 30000.0
    assert result["scenarios"][0]["utilisation_pct"] == 70.0
    assert result["years_to_capacity"] == 4
    assert result["already_over_capacity"] is False
    assert result["partial"] is False


def test_plant_headroom_population_fallback(store: Store, plant: dict[str, object]) -> None:
    _network(store)
    result = hydraulics.plant_headroom(store, "NORTH", horizon_years=3)
    assert result["basis"] == "population_estimate"
    assert result["current_flow_m3d"] == 6300.0
    assert result["years_to_capacity"] is None
    assert result["partial"] is True
    with pytest.raises(DomainError):
        hydraulics.plant_headroom(store, "NORTH", growth_pct_per_year=99.0)
