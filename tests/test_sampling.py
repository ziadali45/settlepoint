"""Sampling schedules: due dates, completion, custody hand-offs."""

from __future__ import annotations

import pytest

from settlepoint import compliance_samples, sampling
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


def test_due_and_complete_schedule(store: Store, plant: dict[str, object]) -> None:
    _schedule(store)
    due = sampling.schedules_due(store, "2026-03-05")
    assert [(row["code"], row["days_overdue"]) for row in due] == [("SCH1", 4)]
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-05T08:00:00Z", "sam"
    )
    done = sampling.complete_schedule(store, ACTOR, "SCH1", "S1")
    assert done["next_due_on"] == "2026-03-12"
    assert done["was_overdue_days"] == 4
    assert sampling.schedules_due(store, "2026-03-05") == []
    compliance_samples.create_sample(
        store, ACTOR, "S2", "NORTH", "influent", "2026-03-06T08:00:00Z", "sam"
    )
    with pytest.raises(DomainError):
        sampling.complete_schedule(store, ACTOR, "SCH1", "S2")
    sampling.set_schedule_active(store, ACTOR, "SCH1", False)
    assert sampling.list_schedules(store, active_only=True) == []
    with pytest.raises(DomainError) as exc:
        sampling.complete_schedule(store, ACTOR, "SCH1", "S1")
    assert exc.value.code == "conflict"


def test_custody_chain_tracks_holder_and_condition(store: Store, plant: dict[str, object]) -> None:
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T08:00:00Z", "sam"
    )
    sampling.record_custody(
        store, ACTOR, "S1", "sam", "courier", "2026-03-01T10:00:00Z", seal_code="SEAL9"
    )
    sampling.record_custody(
        store, ACTOR, "S1", "courier", "lab", "2026-03-01T15:00:00Z", condition="intact"
    )
    chain = sampling.custody_chain(store, "S1")
    assert chain["hand_offs"] == 2
    assert chain["current_holder"] == "lab"
    assert chain["intact"] is True
    with pytest.raises(DomainError) as exc:
        sampling.record_custody(store, ACTOR, "S1", "sam", "other", "2026-03-01T16:00:00Z")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError):
        sampling.record_custody(store, ACTOR, "S1", "lab", "archive", "2026-03-01T14:00:00Z")
    sampling.record_custody(
        store, ACTOR, "S1", "lab", "archive", "2026-03-02T09:00:00Z", condition="damaged"
    )
    chain = sampling.custody_chain(store, "S1")
    assert chain["condition_flags"] == 1
    assert chain["intact"] is False
