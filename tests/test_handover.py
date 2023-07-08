"""Shift handover: snapshot, acknowledgement, digest."""

from __future__ import annotations

import pytest

from settlepoint import alarms, handover, maintenance
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_handover_snapshot_and_acknowledge(store: Store, plant: dict[str, object]) -> None:
    alarms.raise_alarm(store, ACTOR, "AL1", "NORTH", "blower trip", severity="high")
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect blower")
    created = handover.create_handover(
        store,
        ACTOR,
        "HO1",
        "NORTH",
        "2026-03-01",
        "alice",
        shift_name="night",
        summary="Blower 2 tripped twice",
        open_issues="Watch DO in lane 3",
    )
    assert created["status"] == "open"
    assert created["snapshot"]["active_alarms"] == 1
    assert created["snapshot"]["open_work_orders"] == 1
    digest = handover.handover_digest(store, "NORTH")
    assert digest["unacknowledged"] == 1
    acked = handover.acknowledge_handover(store, ACTOR, "HO1", incoming="bob")
    assert acked["status"] == "acknowledged"
    assert acked["incoming"] == "bob"
    assert acked["acknowledged_at"] is not None
    with pytest.raises(DomainError):
        handover.acknowledge_handover(store, ACTOR, "HO1")
    assert handover.handover_digest(store, "NORTH")["unacknowledged"] == 0


def test_handover_validation_and_listing(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        handover.create_handover(
            store, ACTOR, "HO1", "NORTH", "2026-03-01", "alice", shift_name="graveyard"
        )
    handover.create_handover(store, ACTOR, "HO1", "NORTH", "2026-03-01", "alice")
    handover.create_handover(store, ACTOR, "HO2", "NORTH", "2026-03-02", "bob")
    listed = handover.list_handovers(store, "NORTH", status="open")
    assert [row["code"] for row in listed] == ["HO2", "HO1"]
    digest = handover.handover_digest(store)
    assert digest["latest_by_plant"][0]["code"] == "HO2"
