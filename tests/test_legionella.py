"""Legionella: flushing intervals and temperature control band."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import legionella
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    legionella.create_outlet(store, ACTOR, "O1", "NORTH", "Lab tap", "tap")
    legionella.create_outlet(store, ACTOR, "O2", "NORTH", "Shower block", "shower")
    legionella.create_outlet(store, ACTOR, "O3", "NORTH", "Eyewash", "eyewash")
    legionella.record_flush(store, ACTOR, "F1", "O1", "2026-03-10", temperature_c=15.0)
    legionella.record_flush(store, ACTOR, "F2", "O2", "2026-03-01", temperature_c=35.0)


def test_temperature_verdict() -> None:
    assert legionella.temperature_verdict(20.0) == "cold_controlled"
    assert legionella.temperature_verdict(50.0) == "hot_controlled"
    assert legionella.temperature_verdict(35.0) == "growth_range"
    assert legionella.temperature_verdict(None) is None


def test_outlet_and_flush_validation(store: Store, seeded: None) -> None:
    assert len(legionella.list_outlets(store, "NORTH")) == 3
    with pytest.raises(DomainError):
        legionella.create_outlet(store, ACTOR, "O1", "NORTH", "Dup", "tap")
    with pytest.raises(DomainError, match="kind"):
        legionella.create_outlet(store, ACTOR, "O4", "NORTH", "X", "fountain")
    with pytest.raises(DomainError, match="temperature_c"):
        legionella.record_flush(store, ACTOR, "F9", "O1", "2026-03-11", temperature_c=120.0)
    with pytest.raises(DomainError):
        legionella.record_flush(store, ACTOR, "F9", "NOPE", "2026-03-11")


def test_legionella_summary(store: Store, seeded: None) -> None:
    summary = legionella.legionella_summary(store, "NORTH", "2026-03-12")
    entries = {entry["code"]: entry for entry in summary["outlets"]}
    assert entries["O1"]["overdue"] is False
    assert entries["O1"]["temperature_verdict"] == "cold_controlled"
    assert entries["O2"]["overdue"] is True
    assert entries["O2"]["days_since_flush"] == 11
    assert entries["O3"]["last_flushed_on"] is None
    assert set(summary["overdue"]) == {"O2", "O3"}
    assert summary["growth_range"] == ["O2"]


def test_legionella_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "legionella",
        "outlet-add",
        "O1",
        "--plant",
        "NORTH",
        "--location",
        "Lab tap",
        "--kind",
        "tap",
    )
    flushed = cli_ok(
        "legionella",
        "flush",
        "F1",
        "--outlet",
        "O1",
        "--on-date",
        "2026-03-10",
        "--temperature-c",
        "15",
    )
    assert flushed["temperature_verdict"] == "cold_controlled"  # type: ignore[index]
    summary = cli_ok("legionella", "summary", "--plant", "NORTH", "--as-of", "2026-03-12")
    assert summary["overdue"] == []  # type: ignore[index]
