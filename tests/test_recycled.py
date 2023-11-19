"""Recycled water: production, use split and reuse rate."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import billing, recycled
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 20000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 20000.0)
    recycled.record_day(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        1000.0,
        used_process_m3=600.0,
        used_irrigation_m3=200.0,
        used_other_m3=50.0,
    )
    recycled.record_day(
        store, ACTOR, "NORTH", "2026-03-02", 800.0, used_process_m3=500.0, used_irrigation_m3=100.0
    )


def test_record_validation(store: Store, seeded: None) -> None:
    assert len(recycled.list_days(store, "NORTH")) == 2
    with pytest.raises(DomainError, match="exceed production"):
        recycled.record_day(store, ACTOR, "NORTH", "2026-03-03", 100.0, used_process_m3=150.0)
    with pytest.raises(DomainError):
        recycled.record_day(store, ACTOR, "NORTH", "2026-03-01", 100.0)
    with pytest.raises(DomainError):
        recycled.record_day(store, ACTOR, "NOPE", "2026-03-03", 100.0)


def test_recycled_summary(store: Store, seeded: None) -> None:
    summary = recycled.recycled_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["produced_m3"] == 1800.0
    assert summary["used_total_m3"] == 1450.0
    assert summary["unused_m3"] == 350.0
    assert summary["reuse_rate_pct"] == 80.6
    assert summary["treated_flow_m3"] == 40000.0
    assert summary["reuse_share_of_treated_pct"] == 3.62
    assert summary["partial"] is False
    empty = recycled.recycled_summary(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["reuse_rate_pct"] is None


def test_recycled_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "20000")
    recorded = cli_ok(
        "recycled",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--produced-m3",
        "1000",
        "--used-process-m3",
        "600",
        "--used-irrigation-m3",
        "200",
    )
    assert recorded["reuse_rate_pct"] == 80.0  # type: ignore[index]
    summary = cli_ok(
        "recycled", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert summary["used_total_m3"] == 800.0  # type: ignore[index]
    days = cli_ok("recycled", "days", "--plant", "NORTH")
    assert len(days) == 1  # type: ignore[arg-type]


def test_recycled_trend(store: Store, seeded: None) -> None:
    recycled.record_day(store, ACTOR, "NORTH", "2026-04-01", 1000.0, used_process_m3=950.0)
    trend = recycled.recycled_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["reuse_rate_pct"] == 80.6
    assert trend["months"][1]["reuse_rate_pct"] == 95.0
    assert trend["best_month"] == "2026-04"
    assert trend["worst_month"] == "2026-03"
    assert trend["partial"] is False


def test_recycled_compare(store: Store, seeded: None) -> None:
    comparison = recycled.compare_plants(store, "2026-03-01", "2026-03-31")
    assert comparison["best_reuse"] == "NORTH"
    assert comparison["plants"][0]["reuse_rate_pct"] == 80.6
    assert comparison["partial"] is False


def test_recycled_trend_and_compare_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "20000")
    cli_ok(
        "recycled",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--produced-m3",
        "1000",
        "--used-process-m3",
        "800",
    )
    trend = cli_ok("recycled", "trend", "--plant", "NORTH")
    assert trend["best_month"] == "2026-03"  # type: ignore[index]
    comparison = cli_ok("recycled", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert comparison["best_reuse"] == "NORTH"  # type: ignore[index]
