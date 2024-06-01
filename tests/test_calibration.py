"""Hydraulic calibration: observations, error stats, roughness verdicts."""

from __future__ import annotations

import pytest

from settlepoint import calibration, calibration_report, network, network_assets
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


def seed_two_pipes(store: Store) -> None:
    for index, modelled in enumerate((120.0, 110.0, 110.0)):
        observe(store, f"A{index}", "P1", f"2026-03-0{index + 1}", 100.0, modelled)
    for index, modelled in enumerate((80.0, 90.0, 100.0)):
        observe(store, f"B{index}", "P2", f"2026-03-0{index + 1}", 100.0, modelled)


def test_material_cohorts_pool_by_material(networked: Store) -> None:
    seed_two_pipes(networked)
    observe(networked, "C0", "P3", "2026-03-01", 100.0, 130.0)
    result = calibration_report.material_cohorts(networked, "NE")
    assert [cohort["material"] for cohort in result["cohorts"]] == ["pvc", "clay"]
    clay = result["cohorts"][1]
    assert clay["pipes"] == 2
    assert clay["observations"] == 6
    assert clay["bias_pct"] == 1.67
    assert clay["suggested_factor"] == 1.05
    assert clay["partial"] is False
    assert result["cohorts"][0]["partial"] is True
    assert result["partial"] is True
    empty = calibration_report.material_cohorts(networked, "SW")
    assert empty["cohorts"] == []
    assert empty["partial"] is True


def test_catchment_status_calibrated_stale_and_unproven(networked: Store) -> None:
    unproven = calibration_report.catchment_status(networked, "NE", "2026-03-10")
    assert unproven["status"] == "uncalibrated"
    assert unproven["reasons"] == ["no_observations", "coverage_below_half_of_pipes"]
    assert unproven["coverage_pct"] == 0.0
    seed_two_pipes(networked)
    current = calibration_report.catchment_status(networked, "NE", "2026-03-10")
    assert current["status"] == "calibrated"
    assert current["coverage_pct"] == 66.7
    assert current["observed_pipes"] == 2
    assert current["in_service_pipes"] == 3
    assert current["latest_age_days"] == 7
    assert current["partial"] is False
    stale = calibration_report.catchment_status(networked, "NE", "2027-04-01")
    assert stale["status"] == "stale"
    assert stale["reasons"] == ["latest_observation_over_a_year_old"]
    assert stale["partial"] is True


def test_catchment_status_poor_fit_is_uncalibrated(networked: Store) -> None:
    for index in range(3):
        observe(networked, f"D{index}", "P4", f"2026-03-0{index + 1}", 100.0, 140.0)
    result = calibration_report.catchment_status(networked, "SW", "2026-03-10")
    assert result["coverage_pct"] == 100.0
    assert result["rmse_pct"] == 40.0
    assert result["status"] == "uncalibrated"
    assert result["reasons"] == ["rmse_above_ceiling"]


def test_worst_pipes_ranking_and_limit(networked: Store) -> None:
    seed_two_pipes(networked)
    observe(networked, "C0", "P3", "2026-03-01", 100.0, 150.0)
    result = calibration_report.worst_pipes(networked, "NE", limit=2)
    assert [pipe["pipe_code"] for pipe in result["pipes"]] == ["P3", "P1"]
    assert result["pipes"][0]["rmse_pct"] == 50.0
    assert result["ranked_pipes"] == 3
    assert result["partial"] is False
    with pytest.raises(DomainError) as bad_limit:
        calibration_report.worst_pipes(networked, limit=0)
    assert bad_limit.value.code == "invalid_input"
    empty = calibration_report.worst_pipes(networked, "SW")
    assert empty["pipes"] == []
    assert empty["partial"] is True


def test_accept_adjustment_uses_suggested_factor(networked: Store) -> None:
    seed_two_pipes(networked)
    accepted = calibration.accept_adjustment(networked, ACTOR, "ADJ1", "P1", "2026-04-01")
    assert accepted["factor"] == 1.1
    assert accepted["basis_observations"] == 3
    assert accepted["effective_roughness_n"] == 0.0143
    pipe = calibration.pipe_calibration(networked, "P1")
    assert pipe["accepted_factor"] == 1.1
    assert pipe["effective_roughness_n"] == 0.0143
    listed = calibration_report.list_adjustments(networked, "P1")
    assert [row["code"] for row in listed] == ["ADJ1"]
    explicit = calibration.accept_adjustment(
        networked, ACTOR, "ADJ2", "P1", "2026-05-01", factor=1.25, note="survey review"
    )
    assert explicit["effective_roughness_n"] == 0.01625
    assert calibration.pipe_calibration(networked, "P1")["accepted_factor"] == 1.25


def test_accept_adjustment_refusals(networked: Store) -> None:
    observe(networked, "O1", "P1", "2026-03-01", 100.0, 110.0)
    with pytest.raises(DomainError) as thin:
        calibration.accept_adjustment(networked, ACTOR, "ADJ1", "P1", "2026-04-01")
    assert thin.value.code == "conflict"
    seed_two_pipes(networked)
    with pytest.raises(DomainError) as range_error:
        calibration.accept_adjustment(networked, ACTOR, "ADJ2", "P2", "2026-04-01", factor=2.5)
    assert range_error.value.code == "invalid_input"
    calibration.accept_adjustment(networked, ACTOR, "ADJ3", "P2", "2026-04-01")
    with pytest.raises(DomainError) as dup:
        calibration.accept_adjustment(networked, ACTOR, "ADJ3", "P2", "2026-04-02")
    assert dup.value.code == "duplicate"


def test_network_overview_orders_worst_first(networked: Store) -> None:
    seed_two_pipes(networked)
    overview = calibration_report.network_overview(networked, "NORTH", "2026-03-10")
    assert [entry["catchment_code"] for entry in overview["catchments"]] == ["SW", "NE"]
    assert overview["calibrated"] == 1
    assert overview["uncalibrated"] == 1
    assert overview["stale"] == 0
    assert overview["partial"] is True


def test_method_breakdown_separates_survey_methods(networked: Store) -> None:
    seed_two_pipes(networked)
    calibration.record_observation(
        networked, ACTOR, "L1", "P3", "2026-03-01", "level_logger", 100.0, 140.0
    )
    result = calibration_report.method_breakdown(networked, "NE")
    assert [entry["method"] for entry in result["methods"]] == ["level_logger", "flow_survey"]
    logger, survey = result["methods"]
    assert logger["bias_pct"] == 40.0
    assert logger["partial"] is True
    assert survey["observations"] == 6
    assert survey["pipes"] == 2
    assert survey["partial"] is False
    assert result["partial"] is True
    empty = calibration_report.method_breakdown(networked, "SW")
    assert empty["methods"] == []
    assert empty["partial"] is True
