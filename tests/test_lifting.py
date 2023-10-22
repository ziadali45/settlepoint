"""Lifting equipment: examination intervals, quarantine, fitness."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import lifting
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    lifting.create_equipment(store, ACTOR, "CR1", "NORTH", "Overhead crane", "crane", 5000.0)
    lifting.create_equipment(store, ACTOR, "SL1", "NORTH", "Chain sling", "sling", 2000.0)
    lifting.create_equipment(
        store, ACTOR, "AP1", "NORTH", "Access platform", "access_platform", 250.0, lifts_people=True
    )
    lifting.record_examination(store, ACTOR, "E1", "CR1", "2026-01-15", "Inspector", "pass")
    lifting.record_examination(store, ACTOR, "E2", "SL1", "2025-06-01", "Inspector", "pass")


def test_examination_intervals(store: Store, seeded: None) -> None:
    crane = lifting.get_equipment(store, "CR1")
    assert lifting.interval_days(crane) == 365
    sling = lifting.get_equipment(store, "SL1")
    assert lifting.interval_days(sling) == 183
    platform = lifting.get_equipment(store, "AP1")
    assert lifting.interval_days(platform) == 183
    summary = lifting.lifting_summary(store, "NORTH", "2026-03-01")
    entries = {entry["code"]: entry for entry in summary["equipment"]}
    assert entries["CR1"]["fit_for_use"] is True
    assert entries["CR1"]["next_due_on"] == "2027-01-15"
    assert entries["SL1"]["overdue"] is True
    assert entries["AP1"]["last_examined_on"] is None
    assert set(summary["unfit"]) == {"SL1", "AP1"}


def test_failed_examination_quarantines(store: Store, seeded: None) -> None:
    with pytest.raises(DomainError, match="defects"):
        lifting.record_examination(store, ACTOR, "E3", "CR1", "2026-03-01", "Inspector", "fail")
    lifting.record_examination(
        store, ACTOR, "E3", "CR1", "2026-03-01", "Inspector", "fail", defects="Cracked hook block"
    )
    assert lifting.get_equipment(store, "CR1")["status"] == "quarantined"
    summary = lifting.lifting_summary(store, "NORTH", "2026-03-02")
    assert "CR1" in summary["unfit"]
    lifting.record_examination(store, ACTOR, "E4", "CR1", "2026-03-05", "Inspector", "pass")
    assert lifting.get_equipment(store, "CR1")["status"] == "in_service"


def test_lifting_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "lifting",
        "add",
        "CR1",
        "--plant",
        "NORTH",
        "Overhead crane",
        "--kind",
        "crane",
        "--swl-kg",
        "5000",
    )
    cli_ok(
        "lifting",
        "examine",
        "E1",
        "--equipment",
        "CR1",
        "--on-date",
        "2026-01-15",
        "--examiner",
        "Inspector",
        "--result",
        "pass",
    )
    summary = cli_ok("lifting", "summary", "--plant", "NORTH", "--as-of", "2026-03-01")
    assert summary["unfit"] == []  # type: ignore[index]
    equipment = cli_ok("lifting", "list", "--plant", "NORTH")
    assert len(equipment) == 1  # type: ignore[arg-type]
