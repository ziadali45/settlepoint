"""Fire alarm: weekly test rotation and failed points."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import fire
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    fire.create_call_point(store, ACTOR, "CP1", "NORTH", "Main entrance", "Z1")
    fire.create_call_point(store, ACTOR, "CP2", "NORTH", "Blower hall", "Z2")
    fire.create_call_point(store, ACTOR, "CP3", "NORTH", "Sludge building", "Z3")
    fire.record_test(store, ACTOR, "T1", "CP1", "2026-03-09", "pass")
    fire.record_test(store, ACTOR, "T2", "CP2", "2025-11-01", "pass")
    fire.record_test(store, ACTOR, "T3", "CP3", "2026-03-02", "fail", note="No signal at panel")


def test_call_point_validation(store: Store, seeded: None) -> None:
    assert len(fire.list_call_points(store, "NORTH")) == 3
    with pytest.raises(DomainError):
        fire.create_call_point(store, ACTOR, "CP1", "NORTH", "Dup", "Z1")
    with pytest.raises(DomainError, match="result"):
        fire.record_test(store, ACTOR, "T9", "CP1", "2026-03-10", "maybe")
    with pytest.raises(DomainError):
        fire.record_test(store, ACTOR, "T9", "NOPE", "2026-03-10", "pass")


def test_fire_summary(store: Store, seeded: None) -> None:
    summary = fire.fire_summary(store, "NORTH", "2026-03-10")
    entries = {entry["code"]: entry for entry in summary["call_points"]}
    assert entries["CP1"]["rotation_overdue"] is False
    assert entries["CP2"]["rotation_overdue"] is True
    assert entries["CP2"]["days_since_test"] == 129
    assert summary["rotation_overdue"] == ["CP2"]
    assert summary["failed"] == ["CP3"]
    assert summary["next_in_rotation"][0] == "CP2"
    assert summary["days_since_any_test"] == 1
    assert summary["weekly_test_overdue"] is False
    stale = fire.fire_summary(store, "NORTH", "2026-04-01")
    assert stale["weekly_test_overdue"] is True


def test_fire_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "fire",
        "call-point-add",
        "CP1",
        "--plant",
        "NORTH",
        "--location",
        "Main entrance",
        "--zone",
        "Z1",
    )
    cli_ok(
        "fire", "test", "T1", "--call-point", "CP1", "--on-date", "2026-03-09", "--result", "pass"
    )
    summary = cli_ok("fire", "summary", "--plant", "NORTH", "--as-of", "2026-03-10")
    assert summary["failed"] == []  # type: ignore[index]
    points = cli_ok("fire", "call-points", "--plant", "NORTH")
    assert len(points) == 1  # type: ignore[arg-type]
