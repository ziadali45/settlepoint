"""Storm tanks: level accounting, deadlines and readiness."""

from __future__ import annotations

import pytest

from settlepoint import storm_tanks
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def tank(store: Store, plant: dict[str, object]) -> Store:
    storm_tanks.create_tank(store, ACTOR, "ST1", "NORTH", "Storm tank 1", 5000.0, 250.0)
    return store


def test_fill_empty_level_accounting(tank: Store) -> None:
    event = storm_tanks.record_event(
        tank,
        ACTOR,
        "E1",
        "ST1",
        "fill",
        "2026-03-01T10:00:00Z",
        ended_at="2026-03-01T16:00:00Z",
        volume_m3=3000.0,
        rainfall_mm=22.0,
    )
    assert event["level_after_m3"] == pytest.approx(3000.0)
    shown = storm_tanks.get_tank(tank, "ST1")
    assert shown["available_m3"] == pytest.approx(2000.0)
    assert shown["full_pct"] == pytest.approx(60.0)
    storm_tanks.record_event(
        tank,
        ACTOR,
        "E2",
        "ST1",
        "empty",
        "2026-03-02T08:00:00Z",
        ended_at="2026-03-02T20:00:00Z",
        volume_m3=3000.0,
    )
    assert storm_tanks.current_level(tank, "ST1") == 0.0
    summary = storm_tanks.tank_summary(tank, "ST1")
    assert summary["fills"] == 1
    assert summary["mean_emptying_hours"] == pytest.approx(28.0)
    assert summary["late_emptyings"] == 1


def test_fill_past_capacity_and_over_empty_refused(tank: Store) -> None:
    with pytest.raises(DomainError):
        storm_tanks.record_event(
            tank, ACTOR, "E1", "ST1", "fill", "2026-03-01T10:00:00Z", volume_m3=6000.0
        )
    with pytest.raises(DomainError):
        storm_tanks.record_event(
            tank, ACTOR, "E2", "ST1", "empty", "2026-03-01T10:00:00Z", volume_m3=10.0
        )
    with pytest.raises(DomainError):
        storm_tanks.record_event(
            tank, ACTOR, "E3", "ST1", "fill", "2026-03-01T10:00:00Z", volume_m3=0.0
        )


def test_spill_reduces_level_and_is_counted(tank: Store) -> None:
    storm_tanks.record_event(
        tank, ACTOR, "E1", "ST1", "fill", "2026-03-01T10:00:00Z", volume_m3=5000.0
    )
    storm_tanks.record_event(
        tank, ACTOR, "E2", "ST1", "spill", "2026-03-01T18:00:00Z", volume_m3=400.0
    )
    summary = storm_tanks.tank_summary(tank, "ST1")
    assert summary["spills"] == 1
    assert summary["spilled_m3"] == pytest.approx(400.0)
    assert summary["current_level_m3"] == pytest.approx(4600.0)


def test_status_blocked_while_holding_flow(tank: Store) -> None:
    storm_tanks.record_event(
        tank, ACTOR, "E1", "ST1", "fill", "2026-03-01T10:00:00Z", volume_m3=100.0
    )
    with pytest.raises(DomainError):
        storm_tanks.set_status(tank, ACTOR, "ST1", "maintenance")
    storm_tanks.record_event(
        tank, ACTOR, "E2", "ST1", "empty", "2026-03-02T10:00:00Z", volume_m3=100.0
    )
    assert storm_tanks.set_status(tank, ACTOR, "ST1", "maintenance")["status"] == "maintenance"
    with pytest.raises(DomainError):
        storm_tanks.record_event(
            tank, ACTOR, "E3", "ST1", "fill", "2026-03-03T10:00:00Z", volume_m3=10.0
        )


def test_readiness_flags_overdue_emptying(tank: Store) -> None:
    storm_tanks.record_event(
        tank,
        ACTOR,
        "E1",
        "ST1",
        "fill",
        "2026-03-01T10:00:00Z",
        ended_at="2026-03-01T16:00:00Z",
        volume_m3=2000.0,
    )
    ready = storm_tanks.readiness(tank, "NORTH", "2026-03-02T10:00:00Z")
    assert ready["ready"] is True
    assert ready["available_m3"] == pytest.approx(3000.0)
    late = storm_tanks.readiness(tank, "NORTH", "2026-03-04T16:00:00Z")
    assert late["ready"] is False
    assert late["overdue_emptying"][0]["hours_overdue"] == pytest.approx(48.0)
    check = storm_tanks.storm_capacity_check(tank, "NORTH", 4000.0)
    assert check["covers_forecast"] is False
    assert check["headroom_m3"] == pytest.approx(-1000.0)


def test_emptying_plan_caps_rate(tank: Store) -> None:
    storm_tanks.record_event(
        tank, ACTOR, "E1", "ST1", "fill", "2026-03-01T10:00:00Z", volume_m3=3000.0
    )
    plan = storm_tanks.emptying_plan(tank, "ST1", 500.0)
    assert plan["rate_used_m3h"] == pytest.approx(250.0)
    assert plan["rate_capped"] is True
    assert plan["hours_to_empty"] == pytest.approx(12.0)
    assert plan["within_deadline"] is True
    slow = storm_tanks.emptying_plan(tank, "ST1", 100.0)
    assert slow["within_deadline"] is False
