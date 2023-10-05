"""Infiltration: dry-day baseline, rainfall response, ranking."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import billing, infiltration, network
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "C1", "NORTH", "North town", 500.0, 100000)
    for day, flow, rain in (
        ("2026-03-01", 18000.0, 0.0),
        ("2026-03-02", 19000.0, 0.2),
        ("2026-03-03", 18500.0, 0.0),
        ("2026-03-04", 28000.0, 10.0),
        ("2026-03-05", 24000.0, 5.0),
    ):
        billing.record_flow(store, ACTOR, "NORTH", day, flow, rainfall_mm=rain)


def test_infiltration_report(store: Store, seeded: None) -> None:
    report = infiltration.infiltration_report(store, "NORTH", "2026-03-01", "2026-03-31")
    assert report["dry_days"] == 3
    assert report["wet_days"] == 2
    assert report["dry_weather_flow_m3d"] == 18500.0
    assert report["expected_dwf_m3d"] == 15000.0  # 100k PE x 150 L
    assert report["base_infiltration_m3d"] == 3500.0
    assert report["infiltration_share_pct"] == 18.9
    # Wet excess: (28000-18500) + (24000-18500) = 15000 over 15 mm.
    assert report["rainfall_response_m3_per_mm"] == 1000.0
    assert report["rainfall_response_pct_per_mm"] == 5.41
    assert report["high_rainfall_response"] is False
    assert report["partial"] is False


def test_infiltration_partial_and_compare(store: Store, seeded: None) -> None:
    empty = infiltration.infiltration_report(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["dry_weather_flow_m3d"] is None
    comparison = infiltration.compare_plants(store, "2026-03-01", "2026-03-31")
    assert comparison["worst_infiltration"] == "NORTH"
    assert comparison["high_response_plants"] == []


def test_infiltration_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "catchment",
        "add",
        "C1",
        "--plant",
        "NORTH",
        "North town",
        "--area-ha",
        "500",
        "--population-equivalent",
        "100000",
    )
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "18000")
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-02", "28000", "--rainfall-mm", "10")
    report = cli_ok(
        "infiltration",
        "report",
        "--plant",
        "NORTH",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    assert report["base_infiltration_m3d"] == 3000.0  # type: ignore[index]
    comparison = cli_ok("infiltration", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert comparison["worst_infiltration"] == "NORTH"  # type: ignore[index]
