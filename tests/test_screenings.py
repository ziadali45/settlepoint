"""Screenings: load logging, mass per megalitre, disposal cost."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import billing, screenings
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 20000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 20000.0)
    screenings.record_load(
        store,
        ACTOR,
        "S1",
        "NORTH",
        "screenings",
        "2026-03-01",
        4.0,
        washed=True,
        destination="Landfill",
        cost="400.00",
    )
    screenings.record_load(
        store, ACTOR, "S2", "NORTH", "screenings", "2026-03-02", 2.0, cost="260.00"
    )
    screenings.record_load(
        store, ACTOR, "G1", "NORTH", "grit", "2026-03-02", 6.0, washed=True, cost="300.00"
    )


def test_record_validation(store: Store, seeded: None) -> None:
    assert len(screenings.list_loads(store, "NORTH")) == 3
    assert len(screenings.list_loads(store, "NORTH", "grit")) == 1
    with pytest.raises(DomainError):
        screenings.record_load(store, ACTOR, "S1", "NORTH", "grit", "2026-03-03", 1.0)
    with pytest.raises(DomainError, match="kind"):
        screenings.record_load(store, ACTOR, "X1", "NORTH", "rubble", "2026-03-03", 1.0)
    with pytest.raises(DomainError, match="wet_tonnes"):
        screenings.record_load(store, ACTOR, "X1", "NORTH", "grit", "2026-03-03", 0.0)


def test_screenings_summary(store: Store, seeded: None) -> None:
    summary = screenings.screenings_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["loads"] == 3
    assert summary["total_wet_tonnes"] == 12.0
    assert summary["treated_megalitres"] == 40.0
    assert summary["kg_per_megalitre"] == 300.0
    assert summary["total_cost"] == "960.00"
    by_kind = {row["kind"]: row for row in summary["by_kind"]}
    assert by_kind["screenings"]["wet_tonnes"] == 6.0
    assert by_kind["screenings"]["unwashed_tonnes"] == 2.0
    assert by_kind["screenings"]["unwashed_share_pct"] == 33.3
    assert by_kind["screenings"]["cost_per_tonne"] == "110.00"
    assert by_kind["grit"]["kg_per_megalitre"] == 150.0
    assert summary["partial"] is False
    empty = screenings.screenings_summary(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["kg_per_megalitre"] is None


def test_screenings_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "20000")
    cli_ok(
        "screenings",
        "record",
        "S1",
        "--plant",
        "NORTH",
        "--kind",
        "grit",
        "--on-date",
        "2026-03-01",
        "--wet-tonnes",
        "6",
        "--washed",
        "--cost",
        "300.00",
    )
    summary = cli_ok(
        "screenings",
        "summary",
        "--plant",
        "NORTH",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    assert summary["kg_per_megalitre"] == 300.0  # type: ignore[index]
    loads = cli_ok("screenings", "list", "--plant", "NORTH")
    assert len(loads) == 1  # type: ignore[arg-type]


def test_screenings_trend(store: Store, seeded: None) -> None:
    screenings.record_load(
        store, ACTOR, "S9", "NORTH", "grit", "2026-04-02", 10.0, washed=True, cost="500.00"
    )
    trend = screenings.screenings_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["wet_tonnes"] == 12.0
    assert trend["months"][0]["by_kind"] == {"grit": 6.0, "screenings": 6.0}
    assert trend["heaviest_month"] == "2026-03"
    assert trend["partial"] is False


def test_screenings_trend_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "screenings",
        "record",
        "S1",
        "--plant",
        "NORTH",
        "--kind",
        "grit",
        "--on-date",
        "2026-03-01",
        "--wet-tonnes",
        "6",
        "--washed",
        "--cost",
        "300.00",
    )
    trend = cli_ok("screenings", "trend", "--plant", "NORTH")
    assert trend["heaviest_month"] == "2026-03"  # type: ignore[index]
    assert trend["months"][0]["wet_tonnes"] == 6.0  # type: ignore[index]
