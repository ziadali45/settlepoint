"""Carbon intensity: factors, per-m3 and per-kg-BOD denominators."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import billing, carbon, compliance, energy, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Main incomer", "electricity", 12500)
    energy.create_meter(store, ACTOR, "SOL1", "NORTH", "Roof solar", "solar")
    energy.create_meter(store, ACTOR, "DSL1", "NORTH", "Standby diesel", "diesel", 150000)
    for day in ("2026-03-01", "2026-03-02"):
        energy.record_reading(store, ACTOR, "ELEC1", day, 10000.0)
        energy.record_reading(store, ACTOR, "SOL1", day, 1000.0)
        billing.record_flow(store, ACTOR, "NORTH", day, 40000.0)
    energy.record_reading(store, ACTOR, "DSL1", "2026-03-01", 100.0)
    compliance.create_sample(
        store, ACTOR, "IN1", "NORTH", "influent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance.add_result(store, ACTOR, "IN1", "bod5", 300.0, "mg/L")
    compliance.create_sample(
        store, ACTOR, "OUT1", "NORTH", "effluent", "2026-03-01T09:00:00Z", "sam"
    )
    compliance.add_result(store, ACTOR, "OUT1", "bod5", 20.0, "mg/L")


def test_carbon_report_intensities(store: Store, seeded: None) -> None:
    report = carbon.carbon_report(store, "NORTH", "2026-03-01", "2026-03-02")
    # 20,000 kWh x 0.42 + 100 L diesel x 2.68 = 8,400 + 268 kg.
    assert report["total_emissions_kg"] == 8668.0
    assert report["total_emissions_tonnes"] == 8.668
    assert report["electricity_kwh"] == 20000.0
    assert report["generated_kwh"] == 2000.0
    assert report["avoided_emissions_kg"] == 840.0
    assert report["total_flow_m3"] == 80000.0
    assert report["kg_co2e_per_m3"] == round(8668.0 / 80000.0, 6)
    assert report["kwh_per_m3"] == 0.25
    # BOD removed: (300-20) mg/L x 40,000 m3 / 1000 = 11,200 kg/day.
    assert report["bod_removed_kg_d"] == 11200.0
    assert report["bod_removed_kg_estimate"] == 22400.0
    assert report["kg_co2e_per_kg_bod_removed"] == round(8668.0 / 22400.0, 4)
    assert report["partial"] is False
    kinds = {row["kind"]: row for row in report["by_kind"]}
    assert kinds["electricity"]["share_pct"] == round(100.0 * 8400.0 / 8668.0, 1)
    assert kinds["solar"]["emissions_kg"] == 0.0


def test_carbon_report_factor_override_and_partial(store: Store, seeded: None) -> None:
    report = carbon.carbon_report(
        store, "NORTH", "2026-03-01", "2026-03-02", electricity_factor=0.2
    )
    assert report["factors_kg_per_unit"]["electricity"] == 0.2
    assert report["total_emissions_kg"] == 4268.0
    empty = carbon.carbon_report(store, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["total_emissions_kg"] == 0.0
    assert empty["kg_co2e_per_m3"] is None
    assert empty["partial"] is True
    with pytest.raises(DomainError):
        carbon.carbon_report(store, "NORTH", "2026-03-02", "2026-03-01")
    with pytest.raises(DomainError):
        carbon.carbon_report(store, "NORTH", "2026-03-01", "2026-03-02", electricity_factor=-1.0)
    with pytest.raises(DomainError):
        carbon.carbon_report(store, "NOPE", "2026-03-01", "2026-03-02")


def test_monthly_trend_change(store: Store, seeded: None) -> None:
    energy.record_reading(store, ACTOR, "ELEC1", "2026-04-01", 8000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-04-01", 40000.0)
    trend = carbon.monthly_trend(store, "NORTH", "2026-03-01", "2026-04-30")
    months = {row["month"]: row for row in trend["months"]}
    assert months["2026-03"]["emissions_kg"] == 8668.0
    assert months["2026-04"]["emissions_kg"] == 3360.0
    march = 8668.0 / 80000.0
    april = 3360.0 / 40000.0
    assert months["2026-04"]["intensity_change_pct"] == round(100.0 * (april - march) / march, 2)
    assert trend["best_month"] == "2026-04"
    assert trend["worst_month"] == "2026-03"
    assert trend["partial"] is False
    with pytest.raises(DomainError, match="61 months"):
        carbon.monthly_trend(store, "NORTH", "2020-01-01", "2026-01-31")


def test_compare_plants_ranking(store: Store, seeded: None) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    energy.create_meter(store, ACTOR, "ELEC2", "SOUTH", "Incomer", "electricity")
    energy.record_reading(store, ACTOR, "ELEC2", "2026-03-01", 5000.0)
    billing.record_flow(store, ACTOR, "SOUTH", "2026-03-01", 10000.0)
    comparison = carbon.compare_plants(store, "2026-03-01", "2026-03-02")
    ranked = comparison["plants"]
    # NORTH 0.10835 kg/m3 beats SOUTH 0.21 kg/m3.
    assert [row["plant_code"] for row in ranked] == ["NORTH", "SOUTH"]
    assert ranked[0]["rank"] == 1
    assert ranked[1]["kg_co2e_per_m3"] == 0.21
    # SOUTH has no BOD pair, so the comparison is honestly partial.
    assert comparison["partial"] is True


def test_carbon_cli(cli_ok: Callable[..., object]) -> None:
    cli_ok("energy", "meter-add", "ELEC1", "--plant", "NORTH", "Incomer", "--kind", "electricity")
    cli_ok("energy", "record", "--meter", "ELEC1", "2026-03-01", "10000")
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "40000")
    cli_ok(
        "sample",
        "add",
        "IN1",
        "--plant",
        "NORTH",
        "--point",
        "influent",
        "--sampled-at",
        "2026-03-01T08:00:00Z",
        "--sampler",
        "sam",
    )
    cli_ok("sample", "result-add", "IN1", "bod5", "300", "mg/L")
    cli_ok(
        "sample",
        "add",
        "OUT1",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-01T09:00:00Z",
        "--sampler",
        "sam",
    )
    cli_ok("sample", "result-add", "OUT1", "bod5", "20", "mg/L")
    report = cli_ok(
        "carbon", "report", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-01"
    )
    assert report["total_emissions_kg"] == 4200.0  # type: ignore[index]
    trend = cli_ok(
        "carbon", "trend", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert trend["best_month"] == "2026-03"  # type: ignore[index]
    comparison = cli_ok("carbon", "compare", "--since", "2026-03-01", "--until", "2026-03-01")
    assert comparison["plants"][0]["rank"] == 1  # type: ignore[index]
