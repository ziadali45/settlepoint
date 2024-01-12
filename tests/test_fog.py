"""FOG traps: 25% rule, servicing, fill rate."""

from __future__ import annotations

import pytest

from settlepoint import fog
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def trap(store: Store, plant: dict[str, object]) -> Store:
    fog.create_trap(store, ACTOR, "GT1", "NORTH", "Cafe on High Street", 1000.0)
    return store


def test_inspection_thresholds() -> None:
    assert fog.inspection_result(25.0) == "compliant"
    assert fog.inspection_result(25.1) == "advisory"
    assert fog.inspection_result(50.0) == "advisory"
    assert fog.inspection_result(50.1) == "enforcement"


def test_enforcement_blocks_trap_until_serviced(trap: Store) -> None:
    result = fog.record_inspection(trap, ACTOR, "I1", "GT1", "2026-03-01", 65.0)
    assert result["result"] == "enforcement"
    assert fog.get_trap(trap, "GT1")["status"] == "blocked"
    fog.record_service(trap, ACTOR, "S1", "GT1", "2026-03-03", 650.0, cost="180.50")
    shown = fog.get_trap(trap, "GT1")
    assert shown["status"] == "in_service"
    assert shown["next_service_due_on"] == "2026-06-01"


def test_service_volume_capped_by_capacity(trap: Store) -> None:
    with pytest.raises(DomainError):
        fog.record_service(trap, ACTOR, "S1", "GT1", "2026-03-03", 1500.0)


def test_due_and_fill_rate(trap: Store) -> None:
    due = fog.due_traps(trap, "NORTH", "2026-03-01")
    assert due["due"][0]["due_state"] == "never_serviced"
    fog.record_service(trap, ACTOR, "S1", "GT1", "2026-01-01", 200.0)
    fog.record_service(trap, ACTOR, "S2", "GT1", "2026-03-02", 300.0)
    rate = fog.fill_rate(trap, "GT1")
    assert rate["litres_per_day"] == pytest.approx(5.0)
    assert rate["recommended_interval_days"] == 50
    assert rate["interval_too_long"] is True
    due = fog.due_traps(trap, "NORTH", "2026-06-15")
    assert due["due"][0]["due_state"] == "overdue"


def test_summary(trap: Store) -> None:
    fog.record_inspection(trap, ACTOR, "I1", "GT1", "2026-03-01", 30.0)
    fog.record_service(trap, ACTOR, "S1", "GT1", "2026-03-03", 300.0, cost="150")
    summary = fog.fog_summary(trap, "NORTH")
    assert summary["traps"] == 1
    assert summary["advisory_inspections"] == 1
    assert summary["volume_removed_litres"] == pytest.approx(300.0)
    assert summary["service_cost"] == "150.00"
    assert summary["partial"] is False
