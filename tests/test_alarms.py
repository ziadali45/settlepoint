"""Alarms: lifecycle guards, escalation timing, response means."""

from __future__ import annotations

import pytest

from settlepoint import alarms
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

RAISED = "2026-03-01T08:00:00+00:00"


@pytest.fixture()
def raised(store: Store, plant: dict[str, object]) -> dict[str, object]:
    return alarms.raise_alarm(
        store, ACTOR, "AL1", "NORTH", "blower-2 trip", severity="critical", raised_at=RAISED
    )


def test_alarm_lifecycle(store: Store, raised: dict[str, object]) -> None:
    assert raised["status"] == "active"
    assert raised["escalation_minutes"] == 15
    acked = alarms.acknowledge_alarm(store, ACTOR, "AL1", "2026-03-01T08:10:00+00:00")
    assert acked["status"] == "acknowledged"
    assert acked["acknowledged_by"] == ACTOR
    with pytest.raises(DomainError):
        alarms.acknowledge_alarm(store, ACTOR, "AL1")
    shelved = alarms.shelve_alarm(store, ACTOR, "AL1", 4.0, "2026-03-01T09:00:00+00:00")
    assert shelved["status"] == "shelved"
    assert shelved["shelved_until"] == "2026-03-01T13:00:00Z"
    cleared = alarms.clear_alarm(store, ACTOR, "AL1", "2026-03-01T10:00:00+00:00")
    assert cleared["status"] == "cleared"
    with pytest.raises(DomainError):
        alarms.clear_alarm(store, ACTOR, "AL1")
    with pytest.raises(DomainError):
        alarms.shelve_alarm(store, ACTOR, "AL1", 1.0)


def test_alarm_validation(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        alarms.raise_alarm(store, ACTOR, "AL1", "NORTH", "x", severity="urgent")
    with pytest.raises(DomainError):
        alarms.raise_alarm(store, ACTOR, "AL1", "MISSING", "x")
    alarms.raise_alarm(store, ACTOR, "AL1", "NORTH", "x", raised_at=RAISED)
    with pytest.raises(DomainError):
        alarms.raise_alarm(store, ACTOR, "AL1", "NORTH", "x")
    with pytest.raises(DomainError):
        alarms.acknowledge_alarm(store, ACTOR, "AL1", "2026-03-01T07:00:00+00:00")
    with pytest.raises(DomainError):
        alarms.shelve_alarm(store, ACTOR, "AL1", 24 * 31)


def test_alarm_summary_escalation_and_repeats(store: Store, plant: dict[str, object]) -> None:
    for index in range(3):
        alarms.raise_alarm(
            store,
            ACTOR,
            f"AL{index}",
            "NORTH",
            "blower-2 trip",
            severity="critical",
            raised_at=RAISED,
        )
    alarms.acknowledge_alarm(store, ACTOR, "AL0", "2026-03-01T08:30:00+00:00")
    alarms.clear_alarm(store, ACTOR, "AL0", "2026-03-01T09:30:00+00:00")
    summary = alarms.alarm_summary(store, "NORTH", "2026-03-01T09:00:00+00:00")
    assert summary["alarms"] == 3
    assert summary["open"] == 2
    assert summary["active_unacknowledged"] == 2
    assert [row["code"] for row in summary["escalated"]] == ["AL1", "AL2"]
    assert summary["escalated"][0]["age_minutes"] == 60.0
    assert summary["mean_ack_minutes"] == 30.0
    assert summary["mean_clear_minutes"] == 90.0
    assert summary["repeat_sources"] == [{"source": "blower-2 trip", "alarms": 3}]
    listed = alarms.list_alarms(store, "NORTH", status="active")
    assert [row["code"] for row in listed] == ["AL1", "AL2"]
