"""Septage receiving: loads, BOD estimate, revenue, peak day."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import septage
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    septage.record_load(
        store, ACTOR, "T1", "NORTH", "Acme Tankers", "domestic", "2026-03-01", 20.0, charge="300.00"
    )
    septage.record_load(
        store,
        ACTOR,
        "T2",
        "NORTH",
        "Acme Tankers",
        "domestic",
        "2026-03-01",
        10.0,
        bod_mg_l=8000.0,
        charge="150.00",
    )
    septage.record_load(
        store, ACTOR, "T3", "NORTH", "City Waste", "grease_trap", "2026-03-03", 5.0, charge="100.00"
    )


def test_record_validation(store: Store, seeded: None) -> None:
    assert len(septage.list_loads(store, "NORTH")) == 3
    assert len(septage.list_loads(store, "NORTH", "Acme Tankers")) == 2
    with pytest.raises(DomainError):
        septage.record_load(store, ACTOR, "T1", "NORTH", "X", "domestic", "2026-03-04", 1.0)
    with pytest.raises(DomainError, match="source_kind"):
        septage.record_load(store, ACTOR, "T4", "NORTH", "X", "industrial", "2026-03-04", 1.0)
    with pytest.raises(DomainError, match="volume_m3"):
        septage.record_load(store, ACTOR, "T4", "NORTH", "X", "domestic", "2026-03-04", 0.0)


def test_septage_summary(store: Store, seeded: None) -> None:
    summary = septage.septage_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["loads"] == 3
    assert summary["volume_m3"] == 35.0
    # BOD: 20 m3 at default 6000 + 10 at 8000 + 5 at default = 230 kg.
    assert summary["bod_kg"] == 230.0
    assert summary["bod_sampled_loads"] == 1
    assert summary["revenue"] == "550.00"
    assert summary["revenue_per_m3"] == "15.71"
    assert summary["peak_day"] == "2026-03-01"
    assert summary["peak_day_volume_m3"] == 30.0
    by_source = {row["source_kind"]: row for row in summary["by_source"]}
    assert by_source["domestic"]["share_pct"] == 85.7
    assert summary["partial"] is False
    assert septage.septage_summary(store, "NORTH", "2027-01-01", "2027-01-31")["partial"] is True


def test_septage_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "septage",
        "receive",
        "T1",
        "--plant",
        "NORTH",
        "--haulier",
        "Acme Tankers",
        "--source",
        "domestic",
        "--on-date",
        "2026-03-01",
        "--volume-m3",
        "20",
        "--charge",
        "300.00",
    )
    summary = cli_ok(
        "septage", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert summary["volume_m3"] == 20.0  # type: ignore[index]
    loads = cli_ok("septage", "list", "--plant", "NORTH")
    assert len(loads) == 1  # type: ignore[arg-type]
