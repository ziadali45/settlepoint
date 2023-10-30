"""Vibration: severity zones, doubling trend, hot bearings."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import assets, vibration
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Duty pump", "pump")
    assets.create_asset(store, ACTOR, "BL1", "NORTH", "Blower", "blower")
    assets.create_asset(store, ACTOR, "MX1", "NORTH", "Mixer", "mixer")
    vibration.record_reading(store, ACTOR, "V1", "PUMP1", "2026-02-01", 1.8)
    vibration.record_reading(
        store, ACTOR, "V2", "PUMP1", "2026-03-01", 3.9, bearing_temperature_c=72.0
    )
    vibration.record_reading(
        store, ACTOR, "V3", "BL1", "2026-03-01", 8.4, bearing_temperature_c=95.0
    )
    vibration.record_reading(store, ACTOR, "V4", "MX1", "2026-03-01", 1.2)


def test_zones() -> None:
    assert vibration.zone_for(2.3) == "good"
    assert vibration.zone_for(2.4) == "satisfactory"
    assert vibration.zone_for(4.5) == "satisfactory"
    assert vibration.zone_for(7.1) == "unsatisfactory"
    assert vibration.zone_for(7.2) == "unacceptable"


def test_record_validation(store: Store, seeded: None) -> None:
    assert len(vibration.list_readings(store, "PUMP1")) == 2
    with pytest.raises(DomainError):
        vibration.record_reading(store, ACTOR, "V1", "PUMP1", "2026-03-02", 1.0)
    with pytest.raises(DomainError):
        vibration.record_reading(store, ACTOR, "V9", "NOPE", "2026-03-02", 1.0)
    with pytest.raises(DomainError, match="bearing_temperature_c"):
        vibration.record_reading(
            store, ACTOR, "V9", "PUMP1", "2026-03-02", 1.0, bearing_temperature_c=250.0
        )


def test_vibration_summary(store: Store, seeded: None) -> None:
    summary = vibration.vibration_summary(store, "NORTH")
    assert [entry["code"] for entry in summary["assets"]] == ["BL1", "PUMP1", "MX1"]
    entries = {entry["code"]: entry for entry in summary["assets"]}
    assert entries["PUMP1"]["zone"] == "satisfactory"
    assert entries["PUMP1"]["change_pct"] == 116.7
    assert entries["PUMP1"]["doubled"] is True
    assert entries["BL1"]["zone"] == "unacceptable"
    assert entries["BL1"]["bearing_hot"] is True
    assert summary["unsatisfactory_or_worse"] == ["BL1"]
    assert summary["doubled"] == ["PUMP1"]
    assert summary["bearing_hot"] == ["BL1"]


def test_vibration_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok("asset", "add", "PUMP1", "--plant", "NORTH", "Duty pump", "--kind", "pump")
    recorded = cli_ok(
        "asset",
        "vibration-record",
        "V1",
        "--asset",
        "PUMP1",
        "--on-date",
        "2026-03-01",
        "--velocity-mm-s",
        "1.8",
    )
    assert recorded["zone"] == "good"  # type: ignore[index]
    summary = cli_ok("asset", "vibration-summary", "--plant", "NORTH")
    assert summary["unsatisfactory_or_worse"] == []  # type: ignore[index]
    readings = cli_ok("asset", "vibration-readings", "--asset", "PUMP1")
    assert len(readings) == 1  # type: ignore[arg-type]
