"""Confined-space permits: atmosphere limits, validity, board."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import confined
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner

SAFE = (20.9, 2.0, 0.0)


def issue(store: Store, code: str = "E1", **overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "location": "Wet well 2",
        "work": "Pump inspection",
        "entrants": 2,
        "attendant": "Sam",
        "rescue_plan": "Tripod and winch rigged",
        "valid_from": "2026-03-01T08:00:00Z",
        "valid_until": "2026-03-01T16:00:00Z",
    }
    values.update(overrides)
    return confined.issue_permit(
        store,
        ACTOR,
        code,
        "NORTH",
        str(values["location"]),
        str(values["work"]),
        int(values["entrants"]),  # type: ignore[arg-type]
        str(values["attendant"]),
        str(values["rescue_plan"]),
        SAFE[0],
        SAFE[1],
        SAFE[2],
        str(values["valid_from"]),
        str(values["valid_until"]),
    )


def test_atmosphere_limits() -> None:
    assert confined.atmosphere_problems(20.9, 2.0, 0.0) == []
    assert len(confined.atmosphere_problems(18.0, 2.0, 0.0)) == 1
    assert len(confined.atmosphere_problems(24.0, 2.0, 0.0)) == 1
    assert len(confined.atmosphere_problems(20.9, 10.0, 0.0)) == 1
    assert len(confined.atmosphere_problems(20.9, 2.0, 10.0)) == 1
    assert len(confined.atmosphere_problems(18.0, 50.0, 50.0)) == 3


def test_issue_refuses_unsafe_or_incomplete(store: Store, plant: dict[str, object]) -> None:
    permit = issue(store)
    assert permit["status"] == "issued"
    with pytest.raises(DomainError, match="unsafe atmosphere"):
        confined.issue_permit(
            store,
            ACTOR,
            "E2",
            "NORTH",
            "Tank",
            "Clean",
            1,
            "Sam",
            "Winch",
            18.0,
            2.0,
            0.0,
            "2026-03-01T08:00:00Z",
            "2026-03-01T12:00:00Z",
        )
    with pytest.raises(DomainError, match="rescue_plan"):
        issue(store, "E2", rescue_plan="  ")
    with pytest.raises(DomainError, match="attendant"):
        issue(store, "E2", attendant="")
    with pytest.raises(DomainError, match="12 hours"):
        issue(store, "E2", valid_until="2026-03-02T09:00:00Z")
    with pytest.raises(DomainError, match="after valid_from"):
        issue(store, "E2", valid_until="2026-03-01T07:00:00Z")
    with pytest.raises(DomainError, match="entrants"):
        issue(store, "E2", entrants=0)


def test_close_and_board(store: Store, plant: dict[str, object]) -> None:
    issue(store, "E1")
    issue(store, "E2", valid_from="2026-02-01T08:00:00Z", valid_until="2026-02-01T12:00:00Z")
    board = confined.permit_board(store, "NORTH", "2026-03-01T10:00:00Z")
    assert [p["code"] for p in board["live"]] == ["E1"]
    assert board["live"][0]["hours_remaining"] == 6.0
    assert board["live_entrants"] == 2
    assert [p["code"] for p in board["expired_unclosed"]] == ["E2"]
    closed = confined.close_permit(store, ACTOR, "E1", closed_at="2026-03-01T15:00:00Z")
    assert closed["status"] == "closed"
    with pytest.raises(DomainError, match="already closed"):
        confined.close_permit(store, ACTOR, "E1")
    cancelled = confined.close_permit(store, ACTOR, "E2", cancelled=True, note="stood down")
    assert cancelled["status"] == "cancelled"
    board = confined.permit_board(store, "NORTH", "2026-03-01T10:00:00Z")
    assert board["live"] == [] and board["expired_unclosed"] == []


def test_entry_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    issued = cli_ok(
        "entry",
        "issue",
        "E1",
        "--plant",
        "NORTH",
        "--location",
        "Wet well 2",
        "--work",
        "Pump inspection",
        "--entrants",
        "2",
        "--attendant",
        "Sam",
        "--rescue-plan",
        "Tripod and winch",
        "--oxygen-pct",
        "20.9",
        "--h2s-ppm",
        "2",
        "--lel-pct",
        "0",
        "--valid-from",
        "2026-03-01T08:00:00Z",
        "--valid-until",
        "2026-03-01T16:00:00Z",
    )
    assert issued["status"] == "issued"  # type: ignore[index]
    board = cli_ok("entry", "board", "--plant", "NORTH", "--at", "2026-03-01T10:00:00Z")
    assert board["live_entrants"] == 2  # type: ignore[index]
    closed = cli_ok("entry", "close", "E1", "--at", "2026-03-01T15:00:00Z")
    assert closed["status"] == "closed"  # type: ignore[index]
