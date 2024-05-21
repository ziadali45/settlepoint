"""Hydraulic calibration: observations, error stats, roughness verdicts."""

from __future__ import annotations

import pytest

from settlepoint import calibration, network, network_assets
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def networked(store: Store, plant: dict[str, object]) -> Store:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 50.0, 4000)
    for code, cover, invert in (
        ("MH1", 52.4, 49.2),
        ("MH2", 51.8, 48.4),
        ("MH3", 51.0, 47.6),
        ("MH4", 50.2, 46.8),
    ):
        network_assets.create_manhole(store, ACTOR, code, "NE", cover - invert, cover, invert)
    network_assets.create_manhole(store, ACTOR, "MH5", "SW", 3.0, 40.0, 37.0)
    network_assets.create_manhole(store, ACTOR, "MH6", "SW", 3.0, 39.0, 36.0)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 300, 80.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P3", "MH3", "MH4", 225, 60.0, "pvc")
    network_assets.create_pipe(store, ACTOR, "P4", "MH5", "MH6", 300, 70.0, "concrete")
    return store


def observe(
    store: Store, code: str, pipe: str, day: str, observed: float, modelled: float, **kw: float
) -> dict[str, object]:
    return calibration.record_observation(
        store, ACTOR, code, pipe, day, "flow_survey", observed, modelled, **kw
    )


def test_record_observation_enriches_error(networked: Store) -> None:
    row = observe(
        networked,
        "O1",
        "P1",
        "2026-03-01",
        100.0,
        120.0,
        observed_level_m=1.0,
        modelled_level_m=1.2,
    )
    assert row["error_l_s"] == 20.0
    assert row["error_pct"] == 20.0
    assert row["level_error_m"] == 0.2
    assert row["within_tolerance"] is False
    exact = observe(networked, "O2", "P1", "2026-03-02", 100.0, 105.0)
    assert exact["within_tolerance"] is True
    assert exact["level_error_m"] is None


def test_record_observation_refusals(networked: Store) -> None:
    observe(networked, "O1", "P1", "2026-03-01", 100.0, 110.0)
    with pytest.raises(DomainError) as dup:
        observe(networked, "O1", "P1", "2026-03-02", 100.0, 110.0)
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as wild:
        observe(networked, "O2", "P1", "2026-03-02", 10.0, 200.0)
    assert wild.value.code == "invalid_input"
    with pytest.raises(DomainError) as half_level:
        observe(networked, "O3", "P1", "2026-03-02", 100.0, 110.0, observed_level_m=1.0)
    assert half_level.value.code == "invalid_input"
    with pytest.raises(DomainError) as method:
        calibration.record_observation(
            networked, ACTOR, "O4", "P1", "2026-03-02", "guesswork", 100.0, 110.0
        )
    assert method.value.code == "invalid_input"
    with pytest.raises(DomainError) as actor:
        calibration.record_observation(
            networked, None, "O5", "P1", "2026-03-02", "tracer", 100.0, 110.0
        )
    assert actor.value.code == "actor_required"
    with pytest.raises(DomainError) as missing:
        observe(networked, "O6", "NOPE", "2026-03-02", 100.0, 110.0)
    assert missing.value.code == "not_found"
    network_assets.set_pipe_status(networked, ACTOR, "P3", "abandoned")
    with pytest.raises(DomainError) as abandoned:
        observe(networked, "O7", "P3", "2026-03-02", 100.0, 110.0)
    assert abandoned.value.code == "conflict"


def test_pipe_calibration_statistics_and_factor(networked: Store) -> None:
    observe(networked, "O1", "P1", "2026-03-01", 100.0, 120.0)
    observe(networked, "O2", "P1", "2026-03-02", 100.0, 110.0)
    observe(networked, "O3", "P1", "2026-03-03", 200.0, 220.0)
    result = calibration.pipe_calibration(networked, "P1")
    assert result["observations"] == 3
    assert result["bias_pct"] == 13.33
    assert result["mae_pct"] == 13.33
    assert result["rmse_pct"] == 14.14
    assert result["max_abs_error_pct"] == 20.0
    assert result["within_tolerance_pct"] == 66.7
    assert result["suggested_factor"] == 1.1
    assert result["base_roughness_n"] == 0.013
    assert result["suggested_roughness_n"] == 0.0143
    assert result["recommendation"] == "adjust_roughness"
    assert result["partial"] is False
    assert result["latest_observed_on"] == "2026-03-03"


def test_pipe_calibration_insufficient_and_keep(networked: Store) -> None:
    empty = calibration.pipe_calibration(networked, "P2")
    assert empty["observations"] == 0
    assert empty["bias_pct"] is None
    assert empty["suggested_factor"] is None
    assert empty["recommendation"] == "insufficient_data"
    assert empty["partial"] is True
    for index, modelled in enumerate((102.0, 98.0, 101.0)):
        observe(networked, f"K{index}", "P2", f"2026-03-0{index + 1}", 100.0, modelled)
    kept = calibration.pipe_calibration(networked, "P2")
    assert kept["bias_pct"] == 0.33
    assert kept["recommendation"] == "keep_roughness"
    listed = calibration.list_observations(networked, pipe_code="P2")
    assert [row["code"] for row in listed] == ["K2", "K1", "K0"]
    assert calibration.list_observations(networked, catchment_code="SW") == []
    march = calibration.list_observations(networked, since="2026-03-02", until="2026-03-02")
    assert [row["code"] for row in march] == ["K1"]


def test_investigate_when_factor_is_extreme(networked: Store) -> None:
    for index in range(3):
        observe(networked, f"X{index}", "P3", f"2026-03-0{index + 1}", 100.0, 300.0)
    result = calibration.pipe_calibration(networked, "P3")
    assert result["suggested_factor"] == 3.0
    assert result["recommendation"] == "investigate_before_adjusting"
    with pytest.raises(DomainError) as refused:
        calibration.accept_adjustment(networked, ACTOR, "A1", "P3", "2026-04-01")
    assert refused.value.code == "conflict"
