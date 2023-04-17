"""Sampling schedules: due dates, completion, custody hand-offs."""

from __future__ import annotations

import pytest

from settlepoint import sampling
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _schedule(store: Store) -> dict[str, object]:
    return sampling.create_schedule(
        store, ACTOR, "SCH1", "NORTH", "effluent", "bod5", 7, "2026-03-01"
    )


def test_create_and_list_schedule(store: Store, plant: dict[str, object]) -> None:
    schedule = _schedule(store)
    assert schedule["next_due_on"] == "2026-03-01"
    assert schedule["active"] == 1
    rows = sampling.list_schedules(store, plant_code="NORTH", active_only=True)
    assert [row["code"] for row in rows] == ["SCH1"]


def test_schedule_rejects_bad_frequency(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as exc:
        sampling.create_schedule(store, ACTOR, "SCH1", "NORTH", "effluent", "bod5", 0, "2026-03-01")
    assert exc.value.code == "invalid_input"
    _schedule(store)
    with pytest.raises(DomainError) as exc:
        _schedule(store)
    assert exc.value.code == "duplicate"
