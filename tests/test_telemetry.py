"""Telemetry: threshold breaches, quality filtering, staleness."""

from __future__ import annotations

import pytest

from settlepoint import telemetry
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def sensor(store: Store, plant: dict[str, object]) -> None:
    telemetry.create_sensor(
        store,
        ACTOR,
        "DO1",
        "NORTH",
        "Lane 3 DO",
        "dissolved_oxygen",
        "mg/L",
        low_threshold=1.0,
        high_threshold=4.0,
    )


def test_evaluation_breaches_and_runs(store: Store, sensor: None) -> None:
    values = [2.0, 0.5, 0.8, 2.5, 5.0, 2.0]
    for hour, value in enumerate(values):
        result = telemetry.record_reading(
            store, ACTOR, "DO1", f"2026-03-01T{hour:02d}:00:00+00:00", value
        )
    assert result["breach"] is None
    telemetry.record_reading(store, ACTOR, "DO1", "2026-03-01T06:00:00+00:00", 99.0, quality="bad")
    evaluation = telemetry.sensor_evaluation(store, "DO1")
    assert evaluation["readings"] == 6
    assert evaluation["breaches"] == 3
    assert evaluation["breach_pct"] == 50.0
    assert evaluation["longest_breach_run"] == 2
    assert evaluation["maximum"] == 5.0
    assert evaluation["first_breach_at"] == "2026-03-01T01:00:00Z"


def test_telemetry_validation_and_summary(store: Store, sensor: None) -> None:
    with pytest.raises(DomainError):
        telemetry.create_sensor(
            store, ACTOR, "DO2", "NORTH", "X", "do", "mg/L", low_threshold=5.0, high_threshold=1.0
        )
    telemetry.record_reading(store, ACTOR, "DO1", "2026-03-01T00:00:00+00:00", 0.5)
    with pytest.raises(DomainError):
        telemetry.record_reading(store, ACTOR, "DO1", "2026-03-01T00:00:00+00:00", 1.0)
    summary = telemetry.telemetry_summary(store, "NORTH", as_of="2026-03-03T00:00:00+00:00")
    assert summary["sensors"] == 1
    assert summary["breaching_sensors"] == ["DO1"]
    assert summary["stale_sensors"] == ["DO1"]
    fresh = telemetry.telemetry_summary(store, "NORTH", as_of="2026-03-01T12:00:00+00:00")
    assert fresh["stale_sensors"] == []
