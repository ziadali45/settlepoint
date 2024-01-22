"""Lab turnaround SLAs: policy snapshots, breaches and reporting."""

from __future__ import annotations

import pytest

from settlepoint import lab_sla
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def lab(store: Store, plant: dict[str, object]) -> Store:
    lab_sla.create_policy(
        store, ACTOR, "P-ROUTINE", "NORTH", "Routine", "routine", 48.0, "2026-01-01"
    )
    lab_sla.create_policy(store, ACTOR, "P-URGENT", "NORTH", "Urgent", "urgent", 8.0, "2026-01-01")
    lab_sla.create_policy(
        store, ACTOR, "P-ROUTINE-2", "NORTH", "Routine v2", "routine", 24.0, "2026-02-01"
    )
    return store


def _reported(
    store: Store,
    code: str,
    priority: str,
    parameter: str,
    received: str,
    started: str,
    reported: str,
) -> dict[str, object]:
    lab_sla.receive_job(store, ACTOR, code, "NORTH", f"S-{code}", parameter, priority, received)
    lab_sla.start_job(store, ACTOR, code, started, "sam")
    return lab_sla.report_job(store, ACTOR, code, reported)


def test_policy_in_force_and_due_snapshot(lab: Store) -> None:
    assert lab_sla.policy_in_force(lab, "NORTH", "routine", "2026-01-15")["code"] == "P-ROUTINE"  # type: ignore[index]
    assert lab_sla.policy_in_force(lab, "NORTH", "routine", "2026-02-15")["code"] == "P-ROUTINE-2"  # type: ignore[index]
    assert lab_sla.policy_in_force(lab, "NORTH", "critical", "2026-02-15") is None
    january = lab_sla.receive_job(
        lab, ACTOR, "J1", "NORTH", "S1", "bod5", "routine", "2026-01-10T08:00:00Z"
    )
    assert january["due_at"] == "2026-01-12T08:00:00Z"
    assert january["turnaround_hours"] == 48.0
    february = lab_sla.receive_job(
        lab, ACTOR, "J2", "NORTH", "S2", "bod5", "routine", "2026-02-10T08:00:00Z"
    )
    assert february["due_at"] == "2026-02-11T08:00:00Z"
    assert february["policy_code"] == "P-ROUTINE-2"
    assert [p["code"] for p in lab_sla.list_policies(lab, "NORTH", "routine")] == [
        "P-ROUTINE",
        "P-ROUTINE-2",
    ]


def test_receive_without_policy_and_actor_rules(lab: Store) -> None:
    with pytest.raises(DomainError):
        lab_sla.receive_job(
            lab, ACTOR, "J1", "NORTH", "S1", "bod5", "critical", "2026-01-10T08:00:00Z"
        )
    with pytest.raises(DomainError):
        lab_sla.receive_job(
            lab, None, "J1", "NORTH", "S1", "bod5", "routine", "2026-01-10T08:00:00Z"
        )
    with pytest.raises(DomainError):
        lab_sla.create_policy(lab, ACTOR, "P-URGENT", "NORTH", "Dup", "urgent", 4.0, "2026-03-01")


def test_transitions_and_breach_maths(lab: Store) -> None:
    lab_sla.receive_job(
        lab, ACTOR, "J1", "NORTH", "S1", "ammonia_n", "urgent", "2026-01-10T08:00:00Z"
    )
    with pytest.raises(DomainError):
        lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T10:00:00Z")
    started = lab_sla.start_job(lab, ACTOR, "J1", "2026-01-10T09:00:00Z", "sam")
    assert started["analyst"] == "sam"
    with pytest.raises(DomainError):
        lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T08:30:00Z")
    reported = lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T20:00:00Z")
    assert reported["elapsed_hours"] == 12.0
    assert reported["remaining_hours"] == -4.0
    assert reported["overdue_hours"] == 4.0
    assert reported["breach"] is True
    assert reported["on_time"] is False
    with pytest.raises(DomainError):
        lab_sla.cancel_job(lab, ACTOR, "J1", "2026-01-11T08:00:00Z")
    lab_sla.receive_job(lab, ACTOR, "J2", "NORTH", "S2", "cod", "routine", "2026-01-10T08:00:00Z")
    cancelled = lab_sla.cancel_job(lab, ACTOR, "J2", "2026-01-13T08:00:00Z")
    assert cancelled["status"] == "cancelled"
    assert cancelled["breach"] is False
    assert cancelled["on_time"] is None
