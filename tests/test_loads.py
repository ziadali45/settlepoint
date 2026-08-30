"""Pollutant loads: flow pairing, mass removal, population equivalent."""

from __future__ import annotations

import pytest

from settlepoint import billing, compliance_samples, loads
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _sample(store: Store, code: str, point: str, day: str, bod: float) -> None:
    compliance_samples.create_sample(
        store, ACTOR, code, "NORTH", point, f"{day}T09:00:00+00:00", ACTOR
    )
    compliance_samples.add_result(store, ACTOR, code, "bod5", bod, "mg/L")


@pytest.fixture()
def paired(store: Store, plant: dict[str, object]) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 10000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-02", 20000.0)
    _sample(store, "IN1", "influent", "2026-03-01", 240.0)
    _sample(store, "IN2", "influent", "2026-03-02", 120.0)
    _sample(store, "OUT1", "effluent", "2026-03-01", 12.0)
    _sample(store, "OUT2", "effluent", "2026-03-02", 12.0)
    _sample(store, "IN3", "influent", "2026-03-03", 300.0)  # no flow that day


def test_daily_load_arithmetic() -> None:
    assert loads.daily_load_kg(240.0, 10000.0) == 2400.0
    assert loads.daily_load_kg(0.0, 10000.0) == 0.0
    with pytest.raises(DomainError):
        loads.daily_load_kg(-1.0, 10000.0)


def test_load_report_mass_balance(store: Store, paired: None) -> None:
    report = loads.load_report(store, "NORTH", "bod5")
    assert report["influent"]["paired_days"] == 2
    assert report["influent"]["unpaired_days"] == 1
    # 240 mg/L at 10,000 m3 and 120 mg/L at 20,000 m3 are both 2,400 kg.
    assert report["influent"]["mean_load_kg_d"] == 2400.0
    assert report["influent"]["flow_weighted_mg_l"] == 160.0
    assert report["effluent"]["mean_load_kg_d"] == 180.0
    assert report["removed_kg_d"] == 2220.0
    assert report["removal_efficiency_pct"] == 92.5
    assert report["population_equivalent"] == 40000.0
    assert report["partial"] is False


def test_load_report_partial_without_data(store: Store, plant: dict[str, object]) -> None:
    report = loads.load_report(store, "NORTH", "tss")
    assert report["partial"] is True
    assert report["removal_efficiency_pct"] is None
    assert report["population_equivalent"] is None
    with pytest.raises(DomainError):
        loads.load_report(store, "NORTH", "unobtainium")
