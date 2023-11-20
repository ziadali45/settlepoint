"""Digester: gas yield, methane energy, souring indicators."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import digester
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    digester.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        2000.0,
        1600.0,
        62.0,
        37.0,
        volatile_acids_mg_l=300.0,
        alkalinity_mg_l=3000.0,
    )
    digester.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        2000.0,
        1500.0,
        60.0,
        37.5,
        volatile_acids_mg_l=450.0,
        alkalinity_mg_l=3000.0,
    )
    digester.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-03",
        2200.0,
        1200.0,
        50.0,
        33.0,
        volatile_acids_mg_l=1800.0,
        alkalinity_mg_l=3000.0,
    )


def test_reading_assessment(store: Store, seeded: None) -> None:
    readings = {row["read_on"]: row for row in digester.list_readings(store, "NORTH")}
    good = readings["2026-03-01"]
    assert good["specific_gas_yield_m3_per_kg_vs"] == 0.8
    assert good["methane_m3"] == 992.0
    assert good["va_alkalinity_ratio"] == 0.1
    assert good["stable"] is True
    souring = readings["2026-03-03"]
    assert souring["problems"] == ["low_methane", "souring_risk", "temperature_out_of_band"]
    assert souring["stable"] is False
    with pytest.raises(DomainError):
        digester.record_reading(store, ACTOR, "NORTH", "2026-03-01", 1.0, 1.0, 60.0, 37.0)
    with pytest.raises(DomainError, match="methane_pct"):
        digester.record_reading(store, ACTOR, "NORTH", "2026-03-04", 1.0, 1.0, 120.0, 37.0)


def test_digester_summary(store: Store, seeded: None) -> None:
    summary = digester.digester_summary(store, "NORTH")
    assert summary["readings"] == 3
    assert summary["feed_vs_kg"] == 6200.0
    assert summary["gas_m3"] == 4300.0
    assert summary["specific_gas_yield_m3_per_kg_vs"] == 0.694
    assert summary["methane_m3"] == 2492.0
    assert summary["stable_days"] == 2
    assert len(summary["unstable_days"]) == 1
    assert summary["mean_methane_pct"] == 57.3
    assert digester.digester_summary(store, "NORTH", "2027-01-01")["partial"] is True


def test_digester_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    recorded = cli_ok(
        "digester",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--feed-vs-kg",
        "2000",
        "--gas-m3",
        "1600",
        "--methane-pct",
        "62",
        "--temperature-c",
        "37",
    )
    assert recorded["stable"] is True  # type: ignore[index]
    summary = cli_ok("digester", "summary", "--plant", "NORTH")
    assert summary["gas_m3"] == 1600.0  # type: ignore[index]
    readings = cli_ok("digester", "readings", "--plant", "NORTH")
    assert len(readings) == 1  # type: ignore[arg-type]


def test_digester_trend(store: Store, seeded: None) -> None:
    digester.record_reading(store, ACTOR, "NORTH", "2026-04-01", 2000.0, 1700.0, 63.0, 37.0)
    trend = digester.digester_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["specific_gas_yield_m3_per_kg_vs"] == 0.694
    assert trend["months"][1]["specific_gas_yield_m3_per_kg_vs"] == 0.85
    assert trend["best_month"] == "2026-04"
    assert trend["worst_month"] == "2026-03"


def test_digester_trend_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "digester",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--feed-vs-kg",
        "2000",
        "--gas-m3",
        "1600",
        "--methane-pct",
        "62",
        "--temperature-c",
        "37",
    )
    trend = cli_ok("digester", "trend", "--plant", "NORTH")
    assert trend["best_month"] == "2026-03"  # type: ignore[index]
    assert trend["months"][0]["specific_gas_yield_m3_per_kg_vs"] == 0.8  # type: ignore[index]
