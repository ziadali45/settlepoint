"""Clarifier loading maths and capacity."""

from __future__ import annotations

import pytest

from settlepoint import clarifier
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def tank(store: Store, plant: dict[str, object]) -> Store:
    clarifier.create_clarifier(store, ACTOR, "CL1", "NORTH", "Clarifier 1", 800.0, depth_m=4.0)
    return store


def test_loading_rates(tank: Store) -> None:
    day = clarifier.record_reading(
        tank,
        ACTOR,
        "CL1",
        "2026-03-01",
        19200.0,
        3000.0,
        ras_flow_m3d=9600.0,
        blanket_depth_m=1.0,
        effluent_tss_mg_l=18.0,
    )
    assert day["sor_m_h"] == pytest.approx(1.0)
    assert day["solids_loading_kg_m2_h"] == pytest.approx(4.5)
    assert day["ras_ratio_pct"] == pytest.approx(50.0)
    assert day["performing"] is True


def test_overload_and_blanket_problems(tank: Store) -> None:
    day = clarifier.record_reading(
        tank,
        ACTOR,
        "CL1",
        "2026-03-01",
        38400.0,
        4000.0,
        ras_flow_m3d=19200.0,
        blanket_depth_m=2.6,
        effluent_tss_mg_l=55.0,
    )
    assert day["performing"] is False
    assert "surface_overflow_rate_high" in day["problems"]
    assert "solids_loading_high" in day["problems"]
    assert "blanket_too_deep" in day["problems"]
    assert "effluent_tss_high" in day["problems"]
    summary = clarifier.clarifier_summary(tank, "CL1")
    assert summary["sor_breach_days"] == ["2026-03-01"]
    assert summary["blanket_days"] == ["2026-03-01"]


def test_capacity_check(tank: Store) -> None:
    capacity = clarifier.capacity_check(tank, "NORTH", 25000.0)
    assert capacity["hydraulic_capacity_m3d"] == pytest.approx(28800.0)
    assert capacity["covers_peak"] is True
    assert clarifier.capacity_check(tank, "NORTH", 30000.0)["covers_peak"] is False


def test_clarifier_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "clarifier",
        "add",
        "CL1",
        "--plant",
        "NORTH",
        "Clarifier 1",
        "--surface-area-m2",
        "800",
        "--depth-m",
        "4",
    )
    day = cli_ok(
        "clarifier",
        "record",
        "CL1",
        "--on-date",
        "2026-03-01",
        "--flow-m3d",
        "19200",
        "--mlss-mg-l",
        "3000",
        "--ras-flow-m3d",
        "9600",
    )
    assert day["sor_m_h"] == 1.0
    assert cli_ok("clarifier", "show", "CL1")["latest_sor_m_h"] == 1.0
    assert cli_ok("clarifier", "list", "--plant", "NORTH")
    assert cli_ok("clarifier", "readings", "CL1")
    code, summary = cli("clarifier", "summary", "CL1")
    assert code == 0
    assert summary["days"] == 1
    capacity = cli_ok("clarifier", "capacity", "--plant", "NORTH", "--peak-flow-m3d", "25000")
    assert capacity["covers_peak"] is True
    assert cli_ok("clarifier", "status", "CL1", "standby")["status"] == "standby"
