"""Chemical bunds: 110% rule, defects, overdue summary."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import bunds, chemicals
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric sulphate", "L")
    chemicals.create_chemical(store, ACTOR, "HYPO", "Sodium hypochlorite", "L")
    chemicals.create_chemical(store, ACTOR, "LIME", "Lime", "kg")
    bunds.record_inspection(store, ACTOR, "B1", "FERRIC", "2026-03-01", 12000.0, 10000.0)
    bunds.record_inspection(
        store, ACTOR, "B2", "HYPO", "2025-12-01", 10000.0, 10000.0, rainwater_present=True
    )


def test_inspection_verdicts(store: Store, seeded: None) -> None:
    good = bunds.get_inspection(store, "B1")
    assert good["passed"] is True
    assert good["required_capacity_litres"] == 11000.0
    assert good["capacity_ratio"] == 1.2
    assert good["next_due_on"] == "2026-06-01"
    bad = bunds.get_inspection(store, "B2")
    assert bad["passed"] is False
    assert bad["problems"] == ["undersized", "rainwater_present"]
    with pytest.raises(DomainError):
        bunds.record_inspection(store, ACTOR, "B1", "FERRIC", "2026-03-02", 1.0, 1.0)
    with pytest.raises(DomainError):
        bunds.record_inspection(store, ACTOR, "B3", "NOPE", "2026-03-02", 1.0, 1.0)
    defect = bunds.record_inspection(
        store,
        ACTOR,
        "B3",
        "FERRIC",
        "2026-03-05",
        12000.0,
        10000.0,
        integrity_ok=False,
        defects="Cracked render",
    )
    assert defect["problems"] == ["integrity_failed", "defects_recorded"]


def test_bund_summary(store: Store, seeded: None) -> None:
    summary = bunds.bund_summary(store, "2026-03-15")
    entries = {entry["chemical_code"]: entry for entry in summary["chemicals"]}
    assert entries["FERRIC"]["passed"] is True
    assert entries["FERRIC"]["overdue"] is False
    assert entries["HYPO"]["passed"] is False
    assert entries["HYPO"]["overdue"] is True
    assert entries["LIME"]["problems"] == ["never_inspected"]
    assert set(summary["failed"]) == {"HYPO", "LIME"}
    assert set(summary["overdue"]) == {"HYPO", "LIME"}


def test_bund_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("chemical", "add", "FERRIC", "Ferric sulphate", "--unit", "L")
    inspected = cli_ok(
        "chemical",
        "bund-inspect",
        "B1",
        "--chemical",
        "FERRIC",
        "--on-date",
        "2026-03-01",
        "--bund-capacity-litres",
        "12000",
        "--largest-container-litres",
        "10000",
    )
    assert inspected["passed"] is True  # type: ignore[index]
    summary = cli_ok("chemical", "bund-summary", "--as-of", "2026-03-15")
    assert summary["failed"] == []  # type: ignore[index]
    inspections = cli_ok("chemical", "bund-inspections", "--chemical", "FERRIC")
    assert len(inspections) == 1  # type: ignore[arg-type]
