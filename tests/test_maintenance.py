"""Work orders and incidents: state machines, overdue, backlog."""

from __future__ import annotations

import pytest

from settlepoint import assets, maintenance
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_work_order_lifecycle_with_cost(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "PMP1", "NORTH", "Pump", "pump")
    order = maintenance.create_work_order(
        store,
        ACTOR,
        "WO1",
        "NORTH",
        "Replace seal",
        asset_code="PMP1",
        priority="high",
        due_on="2026-02-01",
        assignee="sam",
    )
    assert order["status"] == "open"
    maintenance.transition_work_order(store, ACTOR, "WO1", "in_progress")
    done = maintenance.transition_work_order(store, ACTOR, "WO1", "completed", cost_cents=12500)
    assert done["status"] == "completed"
    assert done["cost_cents"] == 12500
    assert done["completed_at"] is not None
    with pytest.raises(DomainError) as exc:
        maintenance.transition_work_order(store, ACTOR, "WO1", "open")
    assert exc.value.code == "invalid_transition"


def test_work_order_cannot_skip_to_completed(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect")
    with pytest.raises(DomainError):
        maintenance.transition_work_order(store, ACTOR, "WO1", "completed")


def test_overdue_work_orders(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Late", due_on="2026-01-01")
    maintenance.create_work_order(store, ACTOR, "WO2", "NORTH", "Future", due_on="2027-01-01")
    maintenance.create_work_order(store, ACTOR, "WO3", "NORTH", "No date")
    overdue = maintenance.overdue_work_orders(store, "2026-02-01")
    assert [o["code"] for o in overdue] == ["WO1"]
    assert overdue[0]["days_overdue"] == 31


def test_backlog_counts_and_cost(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "A")
    maintenance.create_work_order(store, ACTOR, "WO2", "NORTH", "B")
    maintenance.transition_work_order(store, ACTOR, "WO2", "in_progress")
    maintenance.transition_work_order(store, ACTOR, "WO2", "completed", cost_cents=500)
    backlog = maintenance.maintenance_backlog(store, "NORTH")
    assert backlog["open_count"] == 1
    assert backlog["completed_cost_cents"] == 500


def test_incident_requires_resolution_to_close(store: Store, plant: dict[str, object]) -> None:
    incident = maintenance.create_incident(
        store,
        ACTOR,
        "INC1",
        "NORTH",
        "Foam on clarifier",
        severity="major",
        opened_at="2026-03-01T06:00:00Z",
    )
    assert incident["status"] == "open"
    with pytest.raises(DomainError):
        maintenance.transition_incident(store, ACTOR, "INC1", "closed")
    maintenance.transition_incident(store, ACTOR, "INC1", "contained")
    closed = maintenance.transition_incident(
        store, ACTOR, "INC1", "closed", resolution="Adjusted wasting rate"
    )
    assert closed["status"] == "closed"
    assert closed["resolution"] == "Adjusted wasting rate"
    assert closed["closed_at"] is not None


def test_incident_list_orders_critical_first(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_incident(store, ACTOR, "INC1", "NORTH", "Minor", severity="minor")
    maintenance.create_incident(store, ACTOR, "INC2", "NORTH", "Spill", severity="critical")
    assert [i["code"] for i in maintenance.list_incidents(store)] == ["INC2", "INC1"]
