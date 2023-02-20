"""Operators and shifts: overlap, rest, length and coverage rules."""

from __future__ import annotations

import pytest

from settlepoint import people
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _operator(store: Store, code: str = "OP1") -> None:
    people.create_operator(store, ACTOR, code, "Sam Reyes", "senior")


def test_create_and_list_operators(store: Store) -> None:
    _operator(store)
    people.create_operator(store, ACTOR, "OP2", "Jo Lee")
    people.set_operator_active(store, ACTOR, "OP2", False)
    assert len(people.list_operators(store)) == 2
    assert [o["code"] for o in people.list_operators(store, active_only=True)] == ["OP1"]


def test_shift_happy_path(store: Store, plant: dict[str, object]) -> None:
    _operator(store)
    shift = people.create_shift(
        store, ACTOR, "SH1", "NORTH", "OP1",
        "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z",
    )
    assert shift["role"] == "operator"
    rows = people.list_shifts(store, plant_code="NORTH")
    assert rows[0]["hours"] == 8.0


def test_overlapping_shift_rejected(store: Store, plant: dict[str, object]) -> None:
    _operator(store)
    people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                        "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z")
    with pytest.raises(DomainError) as exc:
        people.create_shift(store, ACTOR, "SH2", "NORTH", "OP1",
                            "2026-03-01T13:00:00Z", "2026-03-01T21:00:00Z")
    assert exc.value.code == "conflict"


def test_rest_rule_rejected(store: Store, plant: dict[str, object]) -> None:
    _operator(store)
    people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                        "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z")
    with pytest.raises(DomainError) as exc:
        # Only four hours of rest before the next shift.
        people.create_shift(store, ACTOR, "SH2", "NORTH", "OP1",
                            "2026-03-01T18:00:00Z", "2026-03-02T02:00:00Z")
    assert "rest" in exc.value.message
    # Eight hours exactly is allowed.
    people.create_shift(store, ACTOR, "SH3", "NORTH", "OP1",
                        "2026-03-01T22:00:00Z", "2026-03-02T06:00:00Z")


def test_shift_length_and_order(store: Store, plant: dict[str, object]) -> None:
    _operator(store)
    with pytest.raises(DomainError):
        people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                            "2026-03-01T06:00:00Z", "2026-03-01T06:00:00Z")
    with pytest.raises(DomainError):
        people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                            "2026-03-01T00:00:00Z", "2026-03-01T17:00:00Z")


def test_inactive_operator_cannot_be_rostered(
    store: Store, plant: dict[str, object]
) -> None:
    _operator(store)
    people.set_operator_active(store, ACTOR, "OP1", False)
    with pytest.raises(DomainError) as exc:
        people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                            "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z")
    assert exc.value.code == "conflict"


def test_shift_coverage(store: Store, plant: dict[str, object]) -> None:
    _operator(store, "OP1")
    _operator(store, "OP2")
    people.create_shift(store, ACTOR, "SH1", "NORTH", "OP1",
                        "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z")
    people.create_shift(store, ACTOR, "SH2", "NORTH", "OP2",
                        "2026-03-01T14:00:00Z", "2026-03-01T22:00:00Z",
                        role="senior_operator")
    coverage = people.shift_coverage(store, "NORTH", "2026-03-01")
    assert coverage["total_shifts"] == 2
    assert coverage["total_hours"] == 16.0
    empty = people.shift_coverage(store, "NORTH", "2026-03-02")
    assert empty["total_shifts"] == 0
