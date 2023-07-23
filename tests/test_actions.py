"""Corrective actions: evidence-gated completion, overdue summary."""

from __future__ import annotations

import pytest

from settlepoint import actions, maintenance
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def action(store: Store, plant: dict[str, object]) -> dict[str, object]:
    maintenance.create_incident(store, ACTOR, "INC1", "NORTH", "Blower trip")
    return actions.create_action(
        store,
        ACTOR,
        "CA1",
        "NORTH",
        "Fit vibration monitor",
        owner="alice",
        due_on="2026-03-10",
        incident_code="INC1",
    )


def test_action_lifecycle_requires_evidence(store: Store, action: dict[str, object]) -> None:
    assert action["status"] == "open"
    with pytest.raises(DomainError):
        actions.transition_action(store, ACTOR, "CA1", "done")
    actions.transition_action(store, ACTOR, "CA1", "in_progress")
    done = actions.transition_action(
        store, ACTOR, "CA1", "done", evidence="Monitor fitted, WO-9", on_date="2026-03-08"
    )
    assert done["status"] == "done"
    assert done["completed_on"] == "2026-03-08"
    assert done["evidence"] == "Monitor fitted, WO-9"
    with pytest.raises(DomainError):
        actions.transition_action(store, ACTOR, "CA1", "open")


def test_action_summary_overdue(store: Store, action: dict[str, object]) -> None:
    actions.create_action(store, ACTOR, "CA2", "NORTH", "Review SOP", due_on="2026-03-01")
    summary = actions.action_summary(store, "NORTH", as_of="2026-03-15")
    assert summary["open"] == 2
    assert summary["overdue"] == 2
    assert summary["overdue_by_owner"] == {"alice": 1, "(unassigned)": 1}
    assert summary["unassigned_open"] == 1
    assert summary["incidents_with_open_actions"] == ["INC1"]
    listed = actions.list_actions(store, "NORTH", owner="alice")
    assert [row["code"] for row in listed] == ["CA1"]
