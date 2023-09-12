"""Pump efficiency: run logs, specific energy, duty balance."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import assets, pumps
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Duty pump", "pump")
    assets.create_asset(store, ACTOR, "PUMP2", "NORTH", "Standby pump", "pump")
    assets.create_asset(store, ACTOR, "BL1", "NORTH", "Blower", "blower")
    pumps.record_run(
        store,
        ACTOR,
        "PUMP1",
        "2026-03-01",
        20.0,
        starts=10,
        volume_pumped_m3=20000.0,
        energy_kwh=4000.0,
    )
    pumps.record_run(
        store,
        ACTOR,
        "PUMP1",
        "2026-03-02",
        20.0,
        starts=10,
        volume_pumped_m3=20000.0,
        energy_kwh=4000.0,
    )
    pumps.record_run(
        store,
        ACTOR,
        "PUMP2",
        "2026-03-01",
        2.0,
        starts=40,
        volume_pumped_m3=1000.0,
        energy_kwh=400.0,
    )


def test_record_run_validation(store: Store, seeded: None) -> None:
    assert len(pumps.list_runs(store, "PUMP1")) == 2
    with pytest.raises(DomainError):
        pumps.record_run(store, ACTOR, "PUMP1", "2026-03-01", 5.0)
    with pytest.raises(DomainError, match="not a pump"):
        pumps.record_run(store, ACTOR, "BL1", "2026-03-01", 5.0)
    with pytest.raises(DomainError, match="24"):
        pumps.record_run(store, ACTOR, "PUMP1", "2026-03-03", 25.0)
    with pytest.raises(DomainError, match="run hours"):
        pumps.record_run(store, ACTOR, "PUMP1", "2026-03-03", 0.0, starts=3)
    with pytest.raises(DomainError):
        pumps.record_run(store, ACTOR, "NOPE", "2026-03-03", 5.0)


def test_pump_efficiency_ranking(store: Store, seeded: None) -> None:
    result = pumps.pump_efficiency(store, "NORTH")
    by_code = {p["asset_code"]: p for p in result["pumps"]}
    duty = by_code["PUMP1"]
    assert duty["run_hours"] == 40.0
    assert duty["kwh_per_megalitre"] == 200.0  # 8,000 kWh / 40 ML
    assert duty["m3_per_run_hour"] == 1000.0
    assert duty["starts_per_run_hour"] == 0.5
    assert duty["mean_run_minutes"] == 120.0
    assert duty["short_cycling"] is False
    standby = by_code["PUMP2"]
    assert standby["kwh_per_megalitre"] == 400.0
    assert standby["starts_per_run_hour"] == 20.0
    assert standby["short_cycling"] is True
    assert result["worst_specific_energy"] == "PUMP2"
    assert result["short_cycling_pumps"] == ["PUMP2"]
    assert result["partial"] is False


def test_duty_balance(store: Store, seeded: None) -> None:
    balance = pumps.duty_balance(store, "NORTH")
    assert balance["pumps"] == 2
    assert balance["even_share_pct"] == 50.0
    shares = {row["asset_code"]: row["duty_share_pct"] for row in balance["shares"]}
    assert shares["PUMP1"] == 95.2
    assert balance["balanced"] is False
    empty = pumps.pump_efficiency(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert set(empty["idle_pumps"]) == {"PUMP1", "PUMP2"}


def test_pump_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("asset", "add", "PUMP1", "--plant", "NORTH", "Duty pump", "--kind", "pump")
    cli_ok(
        "asset",
        "pump-record",
        "PUMP1",
        "--on-date",
        "2026-03-01",
        "--run-hours",
        "20",
        "--starts",
        "10",
        "--volume-m3",
        "20000",
        "--energy-kwh",
        "4000",
    )
    runs = cli_ok("asset", "pump-runs", "--asset", "PUMP1")
    assert len(runs) == 1  # type: ignore[arg-type]
    efficiency = cli_ok("asset", "pump-efficiency", "--plant", "NORTH")
    assert efficiency["worst_specific_energy"] == "PUMP1"  # type: ignore[index]
    balance = cli_ok("asset", "duty-balance", "--plant", "NORTH")
    assert balance["balanced"] is True  # type: ignore[index]
