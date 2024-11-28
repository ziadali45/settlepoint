"""Primary settlement capture, withdrawal and capacity."""

from __future__ import annotations

import pytest

from settlepoint import primary
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner, assert_asset_cli


@pytest.fixture()
def tank(store: Store, plant: dict[str, object]) -> Store:
    primary.create_tank(store, ACTOR, "P1", "NORTH", "Primary 1", 500.0, volume_m3=1500.0)
    return store


def test_capture_and_withdrawal(tank: Store) -> None:
    day = primary.record_reading(
        tank,
        ACTOR,
        "P1",
        "2026-03-01",
        12000.0,
        influent_tss_mg_l=300.0,
        effluent_tss_mg_l=120.0,
        influent_bod_mg_l=250.0,
        effluent_bod_mg_l=175.0,
        sludge_withdrawn_m3=60.0,
        sludge_solids_pct=4.0,
    )
    assert day["sor_m_h"] == pytest.approx(1.0)
    assert day["retention_hours"] == pytest.approx(3.0)
    assert day["tss_removal_pct"] == pytest.approx(60.0)
    assert day["bod_removal_pct"] == pytest.approx(30.0)
    assert day["solids_captured_kg"] == pytest.approx(2160.0)
    assert day["solids_withdrawn_kg"] == pytest.approx(2400.0)
    assert day["performing"] is True


def test_poor_capture_and_lagging_withdrawal(tank: Store) -> None:
    day = primary.record_reading(
        tank,
        ACTOR,
        "P1",
        "2026-03-01",
        30000.0,
        influent_tss_mg_l=300.0,
        effluent_tss_mg_l=210.0,
        sludge_withdrawn_m3=10.0,
        sludge_solids_pct=3.0,
    )
    assert day["performing"] is False
    assert "surface_overflow_rate_high" in day["problems"]
    assert "tss_removal_low" in day["problems"]
    assert "sludge_withdrawal_lagging_capture" in day["problems"]
    summary = primary.tank_summary(tank, "P1")
    assert summary["low_removal_days"] == ["2026-03-01"]
    assert summary["withdrawal_lag_days"] == ["2026-03-01"]
    assert summary["solids_captured_kg"] == pytest.approx(2700.0)


def test_capacity_and_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    assert_asset_cli(
        cli,
        cli_ok,
        "primary",
        "P1",
        "--plant NORTH 'Primary 1' --surface-area-m2 500 --volume-m3 1500",
        "--on-date 2026-03-01 --flow-m3d 12000 --influent-tss-mg-l 300"
        " --effluent-tss-mg-l 120 --sludge-withdrawn-m3 60 --sludge-solids-pct 4",
        day_key="tss_removal_pct",
        day_value=60.0,
        latest_key="latest_tss_removal_pct",
        latest_value=60.0,
        capacity=("20000", "hydraulic_capacity_m3d", 24000.0),
    )
