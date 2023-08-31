"""Catchment growth forecasting: trajectories and ceiling years."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import growth, network, network_assets
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 80.0, 18000)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")


def test_catchment_forecast_trajectory(store: Store, seeded: None) -> None:
    forecast = growth.catchment_forecast(
        store, "NE", growth_pct_per_year=0.0, horizon_years=5, as_of="2026-01-01"
    )
    first = forecast["series"][0]
    assert first["year"] == 2026
    assert first["population_equivalent"] == 42000.0
    assert first["average_dwf_m3d"] == 6300.0  # 42,000 x 150 L/d
    assert first["peak_dwf_m3d"] == 18900.0
    assert first["bod_load_kg_d"] == 2520.0  # 42,000 x 60 g/d
    assert forecast["series"][-1]["population_equivalent"] == 42000.0
    growing = growth.catchment_forecast(
        store,
        "NE",
        growth_pct_per_year=10.0,
        development_pe_per_year=1000,
        horizon_years=2,
        as_of="2026-01-01",
    )
    # Year 1: 42,000 x 1.1 + 1,000 = 47,200; year 2: 47,200 x 1.1 + 1,000.
    assert growing["series"][1]["population_equivalent"] == 47200.0
    assert growing["series"][2]["population_equivalent"] == 52920.0


def test_ceiling_years(store: Store, seeded: None) -> None:
    # The 300 mm bottleneck is far below peak DWF already, so the
    # bottleneck year is the start year; design flow (42,000 m3/d)
    # needs 280,000 PE and is not reached at 1% in 20 years.
    forecast = growth.catchment_forecast(store, "NE", as_of="2026-01-01")
    assert forecast["bottleneck_reached_year"] == 2026
    assert forecast["design_flow_reached_year"] is None
    assert forecast["partial"] is False
    no_pipes = growth.catchment_forecast(store, "SW", as_of="2026-01-01")
    assert no_pipes["bottleneck_capacity_m3d"] is None
    assert no_pipes["partial"] is True


def test_plant_forecast_aggregates_catchments(store: Store, seeded: None) -> None:
    forecast = growth.plant_growth_forecast(
        store,
        "NORTH",
        growth_pct_per_year=0.0,
        development_pe_per_year=6000,
        horizon_years=1,
        as_of="2026-01-01",
    )
    assert forecast["series"][0]["population_equivalent"] == 60000.0
    # Development split by population share sums back to 6,000.
    assert forecast["series"][1]["population_equivalent"] == 66000.0
    assert forecast["series"][0]["average_dwf_m3d"] == 9000.0
    assert {row["catchment_code"] for row in forecast["catchments"]} == {"NE", "SW"}
    assert forecast["earliest_bottleneck_year"] == 2026


def test_scenarios_and_validation(store: Store, seeded: None) -> None:
    comparison = growth.scenario_comparison(store, "NE", horizon_years=10, as_of="2026-01-01")
    scenarios = {row["scenario"]: row for row in comparison["scenarios"]}
    assert scenarios["low"]["final_population_equivalent"] == 42000.0
    assert scenarios["central"]["final_population_equivalent"] > 42000.0
    assert (
        scenarios["high"]["final_population_equivalent"]
        > scenarios["central"]["final_population_equivalent"]
    )
    with pytest.raises(DomainError):
        growth.catchment_forecast(store, "NE", growth_pct_per_year=25.0)
    with pytest.raises(DomainError):
        growth.catchment_forecast(store, "NE", horizon_years=0)
    with pytest.raises(DomainError):
        growth.catchment_forecast(store, "NE", development_pe_per_year=-1)
    with pytest.raises(DomainError):
        growth.catchment_forecast(store, "NOPE")


def test_growth_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "catchment",
        "add",
        "NE",
        "--plant",
        "NORTH",
        "North East",
        "--area-ha",
        "125.5",
        "--population-equivalent",
        "42000",
    )
    code, forecast = cli("catchment", "forecast", "NE", "--as-of", "2026-01-01")
    assert code == 1  # no pipes: partial answer
    assert forecast["series"][0]["average_dwf_m3d"] == 6300.0  # type: ignore[index]
    code, scenarios = cli(
        "catchment", "scenarios", "NE", "--as-of", "2026-01-01", "--horizon-years", "5"
    )
    assert code == 1  # no bottleneck known: partial
    assert len(scenarios["scenarios"]) == 3  # type: ignore[index]
    plant = cli_ok("catchment", "plant-forecast", "--plant", "NORTH", "--as-of", "2026-01-01")
    assert plant["series"][0]["population_equivalent"] == 42000.0  # type: ignore[index]
