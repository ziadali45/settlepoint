"""Aeration optimisation: DO band verdicts and waste estimation."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import aeration, assets, billing, compliance, energy, telemetry
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    telemetry.create_sensor(store, ACTOR, "DO1", "NORTH", "Lane 1 DO", "dissolved_oxygen", "mg/L")
    telemetry.create_sensor(store, ACTOR, "DO2", "NORTH", "Lane 2 DO", "dissolved_oxygen", "mg/L")
    telemetry.create_sensor(store, ACTOR, "DO3", "NORTH", "Lane 3 DO", "dissolved_oxygen", "mg/L")
    for hour, value in enumerate((3.5, 3.5, 3.5, 3.5)):
        telemetry.record_reading(store, ACTOR, "DO1", f"2026-03-01T{hour:02d}:00:00Z", value)
    for hour, value in enumerate((1.0, 1.0)):
        telemetry.record_reading(store, ACTOR, "DO2", f"2026-03-01T{hour:02d}:00:00Z", value)
    # A bad-quality reading must not move the mean.
    telemetry.record_reading(store, ACTOR, "DO1", "2026-03-01T05:00:00Z", 99.0, quality="bad")
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Incomer", "electricity")
    energy.record_reading(store, ACTOR, "ELEC1", "2026-03-01", 10000.0)
    assets.create_asset(store, ACTOR, "BL1", "NORTH", "Blower 1", "blower")
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 40000.0)
    compliance.create_sample(
        store, ACTOR, "IN1", "NORTH", "influent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance.add_result(store, ACTOR, "IN1", "bod5", 300.0, "mg/L")
    compliance.create_sample(
        store, ACTOR, "OUT1", "NORTH", "effluent", "2026-03-01T09:00:00Z", "sam"
    )
    compliance.add_result(store, ACTOR, "OUT1", "bod5", 20.0, "mg/L")


def test_aeration_check_verdicts_and_saving(store: Store, seeded: None) -> None:
    result = aeration.aeration_check(store, "NORTH", "2026-03-01", "2026-03-01")
    lanes = {lane["sensor_code"]: lane for lane in result["lanes"]}
    assert lanes["DO1"]["verdict"] == "over_aerated"
    assert lanes["DO1"]["mean_do_mg_l"] == 3.5
    assert lanes["DO1"]["mean_excess_do_mg_l"] == 1.0
    assert lanes["DO1"]["over_aerated_pct"] == 100.0
    assert lanes["DO2"]["verdict"] == "under_aerated"
    assert lanes["DO3"]["verdict"] == "no_data"
    # Weighted excess: (1.0 x 4 + 0 x 2) / 6 = 0.667 mg/L.
    assert result["weighted_mean_excess_do_mg_l"] == 0.667
    assert result["estimated_waste_pct"] == 6.67
    # Aeration share 55% of 10,000 kWh = 5,500; waste 6.67% of that.
    assert result["estimated_aeration_kwh"] == 5500.0
    assert result["estimated_saving_kwh"] == round(5500.0 * 0.0666667, 3)
    assert result["bod_removed_kg_d"] == 11200.0
    assert [b["code"] for b in result["blowers"]] == ["BL1"]
    assert len(result["recommendations"]) == 3
    assert result["partial"] is False


def test_aeration_check_custom_band_and_validation(store: Store, seeded: None) -> None:
    result = aeration.aeration_check(
        store, "NORTH", target_low_mg_l=0.5, target_high_mg_l=4.0, aeration_share_pct=60.0
    )
    lanes = {lane["sensor_code"]: lane for lane in result["lanes"]}
    assert lanes["DO1"]["verdict"] == "in_band"
    assert lanes["DO2"]["verdict"] == "in_band"
    assert result["estimated_waste_pct"] == 0.0
    assert result["estimated_saving_kwh"] == 0.0
    with pytest.raises(DomainError):
        aeration.aeration_check(store, "NORTH", target_low_mg_l=3.0, target_high_mg_l=2.0)
    with pytest.raises(DomainError):
        aeration.aeration_check(store, "NORTH", aeration_share_pct=0.0)
    with pytest.raises(DomainError):
        aeration.aeration_check(store, "NOPE")


def test_aeration_check_partial_without_data(store: Store, plant: dict[str, object]) -> None:
    result = aeration.aeration_check(store, "NORTH")
    assert result["lanes"] == []
    assert result["estimated_saving_kwh"] is None
    assert result["partial"] is True


def test_aeration_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "sensor",
        "add",
        "DO1",
        "--plant",
        "NORTH",
        "Lane 1 DO",
        "--parameter",
        "dissolved_oxygen",
        "--unit",
        "mg/L",
    )
    cli_ok("sensor", "record", "DO1", "--recorded-at", "2026-03-01T00:00:00Z", "--value", "3.5")
    cli_ok("energy", "meter-add", "ELEC1", "--plant", "NORTH", "Incomer", "--kind", "electricity")
    cli_ok("energy", "record", "--meter", "ELEC1", "2026-03-01", "10000")
    code, result = cli("aeration", "check", "--plant", "NORTH")
    assert code == 1  # over-aerated lane produces a recommendation
    assert result["lanes"][0]["verdict"] == "over_aerated"  # type: ignore[index]
    assert result["estimated_saving_kwh"] == 550.0  # type: ignore[index]
