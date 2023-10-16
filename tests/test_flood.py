"""Flood defences: freeboard, condition, inspection currency."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import flood
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    flood.create_defence(
        store,
        ACTOR,
        "FD1",
        "NORTH",
        "River wall",
        "bund_wall",
        12.5,
        12.0,
        condition_grade=2,
        last_inspected_on="2026-02-01",
    )
    flood.create_defence(
        store,
        ACTOR,
        "FD2",
        "NORTH",
        "Gate",
        "flood_gate",
        12.1,
        12.0,
        condition_grade=4,
        last_inspected_on="2024-06-01",
    )
    flood.create_defence(store, ACTOR, "FD3", "NORTH", "Embankment", "embankment", 11.8, 12.0)


def test_freeboard_assessment(store: Store, seeded: None) -> None:
    good = flood.get_defence(store, "FD1", "2026-03-01")
    assert good["freeboard_m"] == 0.5
    assert good["at_risk"] is False
    weak = flood.get_defence(store, "FD2", "2026-03-01")
    assert weak["freeboard_m"] == 0.1
    assert weak["problems"] == ["low_freeboard", "poor_condition", "inspection_overdue"]
    below = flood.get_defence(store, "FD3", "2026-03-01")
    assert below["freeboard_m"] == -0.2
    assert "below_design_flood_level" in below["problems"]
    assert "never_inspected" in below["problems"]
    with pytest.raises(DomainError):
        flood.create_defence(store, ACTOR, "FD1", "NORTH", "Dup", "bund_wall", 1.0, 1.0)
    with pytest.raises(DomainError, match="condition_grade"):
        flood.create_defence(
            store, ACTOR, "FD4", "NORTH", "X", "bund_wall", 1.0, 1.0, condition_grade=9
        )


def test_inspect_and_summary(store: Store, seeded: None) -> None:
    inspected = flood.inspect_defence(
        store, ACTOR, "FD2", "2026-03-01", condition_grade=2, crest_level_m=12.6
    )
    assert inspected["at_risk"] is False
    assert inspected["freeboard_m"] == 0.6
    summary = flood.flood_summary(store, "NORTH", "2026-03-01")
    assert summary["at_risk"] == ["FD3"]
    assert summary["plants"][0]["weakest_defence"] == "FD3"
    assert summary["plants"][0]["min_freeboard_m"] == -0.2
    assert summary["partial"] is False


def test_flood_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    added = cli_ok(
        "flood",
        "add",
        "FD1",
        "--plant",
        "NORTH",
        "River wall",
        "--kind",
        "bund_wall",
        "--crest-level-m",
        "12.5",
        "--design-flood-level-m",
        "12.0",
        "--condition-grade",
        "2",
        "--last-inspected-on",
        "2026-02-01",
    )
    assert added["at_risk"] is False  # type: ignore[index]
    summary = cli_ok("flood", "summary", "--plant", "NORTH", "--as-of", "2026-03-01")
    assert summary["at_risk"] == []  # type: ignore[index]
    defences = cli_ok("flood", "list", "--plant", "NORTH", "--as-of", "2026-03-01")
    assert len(defences) == 1  # type: ignore[arg-type]
