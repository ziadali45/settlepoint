"""CHP: efficiency against methane energy, flare and availability."""

from __future__ import annotations

import pytest

from settlepoint import chp, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    # 1000 m3 at 60% methane = 5982 kWh fuel; 2200 electric, 2600 heat.
    chp.record_run(store, ACTOR, "NORTH", "2026-03-01", 1000.0, 60.0, 2200.0, 22.0, heat_kwh=2600.0)
    chp.record_run(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        1000.0,
        60.0,
        1200.0,
        10.0,
        heat_kwh=1000.0,
        flare_m3=400.0,
    )


def test_record_validation(store: Store, seeded: None) -> None:
    days = chp.list_runs(store, "NORTH")
    good = next(day for day in days if day["read_on"] == "2026-03-01")
    assert good["electrical_efficiency_pct"] == pytest.approx(36.8, abs=0.1)
    assert good["total_efficiency_pct"] == pytest.approx(80.2, abs=0.1)
    assert good["performing"] is True
    bad = next(day for day in days if day["read_on"] == "2026-03-02")
    assert set(bad["problems"]) == {"electrical_efficiency_low", "flare_share_high"}
    with pytest.raises(DomainError, match="exceeds the methane energy"):
        chp.record_run(store, ACTOR, "NORTH", "2026-03-03", 100.0, 60.0, 5000.0, 20.0)
    with pytest.raises(DomainError, match="24"):
        chp.record_run(store, ACTOR, "NORTH", "2026-03-03", 1000.0, 60.0, 2000.0, 25.0)
    with pytest.raises(DomainError):
        chp.record_run(store, ACTOR, "NORTH", "2026-03-01", 1000.0, 60.0, 2000.0, 20.0)


def test_summary_trend_compare(store: Store, seeded: None) -> None:
    summary = chp.chp_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["electricity_kwh"] == 3400.0
    assert summary["low_efficiency_days"] == ["2026-03-02"]
    assert summary["high_flare_days"] == ["2026-03-02"]
    assert summary["availability_pct"] == pytest.approx(66.7, abs=0.1)
    trend = chp.chp_trend(store, "NORTH")
    assert trend["months"][0]["electricity_kwh"] == 3400.0
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    chp.record_run(store, ACTOR, "SOUTH", "2026-03-01", 1000.0, 60.0, 2400.0, 23.0)
    compared = chp.compare_plants(store, "2026-03-01", "2026-03-31")
    assert compared["best_efficiency"] == "SOUTH"
    empty = chp.chp_summary(store, "SOUTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["electrical_efficiency_pct"] is None


def test_chp_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    payload = cli_ok(
        "chp",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--gas-m3",
        "1000",
        "--methane-pct",
        "60",
        "--electricity-kwh",
        "2200",
        "--run-hours",
        "22",
        "--heat-kwh",
        "2600",
    )
    assert payload["performing"] is True
    code, payload = cli(
        "chp",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--gas-m3",
        "1000",
        "--methane-pct",
        "60",
        "--electricity-kwh",
        "1200",
        "--run-hours",
        "10",
        "--flare-m3",
        "400",
    )
    assert code == 1
    assert payload["performing"] is False
    code, summary = cli("chp", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["electricity_kwh"] == 3400.0
    assert cli_ok("chp", "runs", "--plant", "NORTH")
    assert cli_ok("chp", "trend", "--plant", "NORTH")["months"]
    code, compared = cli("chp", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["best_efficiency"] == "NORTH"
