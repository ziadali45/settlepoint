"""Grit capture, washing quality, removals and capacity."""

from __future__ import annotations

import pytest

from settlepoint import grit, grit_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def unit(store: Store, plant: dict[str, object]) -> Store:
    grit.create_unit(store, ACTOR, "GR1", "NORTH", "Vortex 1", "vortex", 30000.0)
    return store


def test_capture_and_washing_verdict(unit: Store) -> None:
    day = grit.record_reading(
        unit, ACTOR, "GR1", "2026-03-01", 20000.0, 500.0, 10.0, washwater_m3=400.0, run_hours=20.0
    )
    assert day["capture_kg_per_ml"] == 25.0
    assert day["benchmark_capture_kg_per_ml"] == 20.0
    assert day["capture_vs_benchmark_pct"] == 125.0
    assert day["wash_quality"] == "well_washed"
    assert day["organic_kg"] == 50.0
    assert day["inert_kg"] == 450.0
    assert day["washwater_pct_of_flow"] == 2.0
    assert day["flow_vs_design_pct"] == 66.7
    assert day["problems"] == []
    assert day["performing"] is True
    shown = grit.get_unit(unit, "GR1")
    assert shown["latest_capture_kg_per_ml"] == 25.0
    assert shown["latest_wash_quality"] == "well_washed"


def test_poorly_washed_low_capture_day(unit: Store) -> None:
    day = grit.record_reading(
        unit, ACTOR, "GR1", "2026-03-02", 10000.0, 100.0, 20.0, washwater_m3=600.0
    )
    assert day["capture_kg_per_ml"] == 10.0
    assert day["capture_vs_benchmark_pct"] == 50.0
    assert day["wash_quality"] == "poorly_washed"
    assert day["problems"] == [
        "poorly_washed",
        "capture_below_benchmark",
        "unit_not_running",
        "excess_washwater",
    ]
    assert day["performing"] is False


def test_summary_removal_and_trend(unit: Store) -> None:
    grit.record_reading(
        unit, ACTOR, "GR1", "2026-03-01", 20000.0, 500.0, 10.0, washwater_m3=400.0, run_hours=20.0
    )
    grit.record_reading(unit, ACTOR, "GR1", "2026-03-02", 10000.0, 100.0, 20.0, washwater_m3=600.0)
    removal = grit.record_removal(
        unit, ACTOR, "REM1", "GR1", "2026-03-03", 2.5, disposal_route="landfill", cost="125.00"
    )
    assert removal["cost"] == "125.00"
    assert removal["cost_per_tonne"] == "50.00"
    summary = grit_reports.unit_summary(unit, "GR1")
    assert summary["days"] == 2
    assert summary["flow_m3"] == 30000.0
    assert summary["grit_captured_kg"] == 600.0
    assert summary["capture_kg_per_ml"] == 20.0
    assert summary["capture_vs_benchmark_pct"] == 100.0
    assert summary["mean_volatile_pct"] == 15.0
    assert summary["captured_weighted_volatile_pct"] == 11.67
    assert summary["poorly_washed_days"] == ["2026-03-02"]
    assert summary["washwater_m3"] == 1000.0
    assert summary["mean_run_hours"] == 10.0
    assert summary["removals"] == 1
    assert summary["removed_wet_tonnes"] == 2.5
    assert summary["removal_cost"] == "125.00"
    assert summary["partial"] is False
    grit.record_reading(unit, ACTOR, "GR1", "2026-04-01", 20000.0, 600.0, 12.0, run_hours=24.0)
    trend = grit_reports.grit_trend(unit, "GR1")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["capture_kg_per_ml"] == 20.0
    assert trend["months"][0]["poorly_washed_days"] == 1
    assert trend["months"][1]["capture_kg_per_ml"] == 30.0
    assert trend["best_capture_month"] == "2026-04"


def test_compare_and_capacity(unit: Store) -> None:
    grit.record_reading(unit, ACTOR, "GR1", "2026-03-01", 20000.0, 500.0, 10.0, run_hours=20.0)
    grit.create_unit(unit, ACTOR, "GR2", "NORTH", "Washer 1", "washer", 5000.0)
    grit.record_reading(unit, ACTOR, "GR2", "2026-03-01", 20000.0, 200.0, 10.0, run_hours=10.0)
    grit.create_unit(unit, ACTOR, "GR3", "NORTH", "Detritor 1", "detritor", 10000.0)
    compared = grit_reports.compare_units(unit, "NORTH")
    assert [item["unit_code"] for item in compared["units"]] == ["GR1", "GR2", "GR3"]
    assert compared["best_capture"] == "GR1"
    assert compared["partial"] is True
    capacity = grit_reports.capacity_check(unit, "NORTH", 35000.0)
    assert capacity["counted_units"] == ["GR1", "GR3"]
    assert capacity["excluded_units"] == ["GR2"]
    assert capacity["design_capacity_m3d"] == 40000.0
    assert capacity["headroom_m3d"] == 5000.0
    assert capacity["utilisation_pct"] == 87.5
    assert capacity["covers_peak"] is True
    assert grit_reports.capacity_check(unit, "NORTH", 45000.0)["covers_peak"] is False


def test_grit_errors_and_status(unit: Store) -> None:
    with pytest.raises(DomainError):
        grit.create_unit(unit, None, "GR9", "NORTH", "Bad", "vortex", 1000.0)
    with pytest.raises(DomainError):
        grit.create_unit(unit, ACTOR, "GR9", "NORTH", "Bad", "sieve", 1000.0)
    grit.record_reading(unit, ACTOR, "GR1", "2026-03-01", 20000.0, 500.0, 10.0)
    with pytest.raises(DomainError):
        grit.record_reading(unit, ACTOR, "GR1", "2026-03-01", 20000.0, 500.0, 10.0)
    with pytest.raises(DomainError):
        grit.record_reading(unit, ACTOR, "GR1", "2026-03-02", 20000.0, 500.0, 101.0)
    with pytest.raises(DomainError):
        grit.set_status(unit, ACTOR, "GR1", "in_service")
    assert grit.set_status(unit, ACTOR, "GR1", "maintenance")["status"] == "maintenance"
    with pytest.raises(DomainError):
        grit.record_reading(unit, ACTOR, "GR1", "2026-03-03", 20000.0, 500.0, 10.0)


def test_grit_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "grit", "add", "GR1", "--plant", "NORTH", "Vortex 1", "vortex", "--design-flow-m3d", "30000"
    )
    day = cli_ok(
        "grit",
        "record",
        "GR1",
        "--on-date",
        "2026-03-01",
        "--flow-m3d",
        "20000",
        "--grit-captured-kg",
        "500",
        "--volatile-pct",
        "10",
        "--washwater-m3",
        "400",
        "--run-hours",
        "20",
    )
    assert day["capture_kg_per_ml"] == 25.0
    code, bad = cli(
        "grit",
        "record",
        "GR1",
        "--on-date",
        "2026-03-02",
        "--flow-m3d",
        "10000",
        "--grit-captured-kg",
        "100",
        "--volatile-pct",
        "20",
        "--run-hours",
        "10",
    )
    assert code == 1
    assert bad["wash_quality"] == "poorly_washed"
    assert cli_ok("grit", "show", "GR1")["latest_volatile_pct"] == 20.0
    assert len(cli_ok("grit", "list", "--plant", "NORTH")) == 1
    assert len(cli_ok("grit", "readings", "GR1")) == 2
    removal = cli_ok(
        "grit",
        "removal-add",
        "REM1",
        "GR1",
        "--removed-on",
        "2026-03-03",
        "--wet-tonnes",
        "2.5",
        "--disposal-route",
        "landfill",
        "--cost",
        "125.00",
    )
    assert removal["cost_per_tonne"] == "50.00"
    assert len(cli_ok("grit", "removals", "--unit", "GR1")) == 1
    code, summary = cli("grit", "summary", "GR1")
    assert code == 1
    assert summary["capture_kg_per_ml"] == 20.0
    assert cli_ok("grit", "trend", "GR1")["best_capture_month"] == "2026-03"
    assert cli_ok("grit", "compare", "--plant", "NORTH")["best_capture"] == "GR1"
    capacity = cli_ok("grit", "capacity", "--plant", "NORTH", "--peak-flow-m3d", "25000")
    assert capacity["covers_peak"] is True
    assert cli_ok("grit", "status", "GR1", "standby")["status"] == "standby"
