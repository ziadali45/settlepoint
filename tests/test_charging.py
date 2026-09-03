"""Consent charging: tariff validation, Mogden estimate, invoicing."""

from __future__ import annotations

import pytest

from settlepoint import billing, charging, charging_charges, trade, trade_discharges
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def consent(store: Store, plant: dict[str, object]) -> dict[str, object]:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    return trade.create_consent(
        store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2026-12-31", 500.0
    )


def _tariff(store: Store) -> None:
    charging.set_tariff(
        store,
        ACTOR,
        "TE1",
        fixed_cents=10000,
        reception_cents_per_m3=20,
        volume_cents_per_m3=30,
        bod_cents_per_kg=150,
        ss_cents_per_kg=100,
        reference_bod_mg_l=300.0,
        reference_ss_mg_l=400.0,
        exceedance_surcharge_pct=25.0,
    )


def _discharges(store: Store) -> None:
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-01", 400.0)
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-02", 600.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "bod5", 200.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-02", "bod5", 500.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "tss", 300.0, "mg/L")


def test_tariff_validation_and_replacement(store: Store, consent: dict[str, object]) -> None:
    with pytest.raises(DomainError) as excinfo:
        charging.get_tariff(store, "TE1")
    assert excinfo.value.code == "not_found"
    with pytest.raises(DomainError):
        charging.set_tariff(store, ACTOR, "TE1")
    with pytest.raises(DomainError):
        charging.set_tariff(store, ACTOR, "TE1", fixed_cents=-1)
    with pytest.raises(DomainError):
        charging.set_tariff(store, ACTOR, "TE1", fixed_cents=100, reference_bod_mg_l=0)
    _tariff(store)
    replaced = charging.set_tariff(store, ACTOR, "TE1", fixed_cents=12000)
    assert replaced["fixed_cents"] == 12000
    assert replaced["reception_cents_per_m3"] == 0
    assert charging.get_tariff(store, "TE1")["consent_code"] == "TE1"


def test_estimate_flow_weights_strength_and_surcharges(
    store: Store, consent: dict[str, object]
) -> None:
    _tariff(store)
    _discharges(store)
    estimate = charging.estimate_charge(store, "TE1", "2026-03-01", "2026-03-31")
    assert estimate["discharge_days"] == 2
    assert estimate["volume_m3"] == 1000.0
    # Flow-weighted BOD: (200*400 + 500*600) / 1000 = 380 mg/L.
    assert estimate["bod_mg_l"] == 380.0
    assert estimate["bod_kg"] == 380.0
    assert estimate["bod_assumed"] is False
    assert estimate["bod_samples"] == 2
    # TSS sampled only on the 400 m3 day: 300 mg/L over the whole volume.
    assert estimate["ss_mg_l"] == 300.0
    assert estimate["ss_kg"] == 300.0
    assert estimate["exceedance_days"] == 1
    assert estimate["fixed_cents"] == 10000
    assert estimate["volume_cents"] == 50000
    assert estimate["bod_cents"] == 57000
    assert estimate["ss_cents"] == 30000
    assert estimate["variable_cents"] == 137000
    assert estimate["surcharge_cents"] == 34250
    assert estimate["total_cents"] == 181250
    assert estimate["total"] == "1812.50"
    assert estimate["partial"] is False


def test_estimate_assumes_reference_strength_when_unsampled(
    store: Store, consent: dict[str, object]
) -> None:
    _tariff(store)
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-04-01", 100.0)
    estimate = charging.estimate_charge(store, "TE1", "2026-04-01", "2026-04-30")
    assert estimate["bod_assumed"] is True
    assert estimate["ss_assumed"] is True
    assert estimate["bod_kg"] == 30.0
    assert estimate["ss_kg"] == 40.0
    assert estimate["surcharge_cents"] == 0
    assert estimate["partial"] is True
    empty = charging.estimate_charge(store, "TE1", "2026-05-01", "2026-05-31")
    assert empty["discharge_days"] == 0
    assert empty["total_cents"] == 10000
    assert empty["partial"] is True


def test_create_charge_refuses_duplicate_period(store: Store, consent: dict[str, object]) -> None:
    _tariff(store)
    _discharges(store)
    charge = charging_charges.create_charge(store, ACTOR, "CH1", "TE1", "2026-03-01", "2026-03-31")
    assert charge["status"] == "draft"
    assert charge["total_cents"] == 181250
    assert charge["estimate"]["exceedance_days"] == 1
    with pytest.raises(DomainError) as excinfo:
        charging_charges.create_charge(store, ACTOR, "CH2", "TE1", "2026-03-01", "2026-03-31")
    assert excinfo.value.code == "duplicate"
    listed = charging_charges.list_charges(store, "TE1", "draft")
    assert [row["code"] for row in listed] == ["CH1"]
    assert listed[0]["total"] == "1812.50"


def test_invoice_charge_creates_matching_invoice(store: Store, consent: dict[str, object]) -> None:
    _tariff(store)
    _discharges(store)
    charging_charges.create_charge(store, ACTOR, "CH1", "TE1", "2026-03-01", "2026-03-31")
    invoiced = charging_charges.invoice_charge(store, ACTOR, "CH1", "INV-TE1")
    assert invoiced["status"] == "invoiced"
    assert invoiced["invoice_code"] == "INV-TE1"
    invoice = invoiced["invoice"]
    assert invoice["customer_code"] == "ACME"
    assert invoice["total_cents"] == 181250
    assert [line["amount_cents"] for line in invoice["lines"]] == [10000, 137000, 34250]
    with pytest.raises(DomainError) as excinfo:
        charging_charges.invoice_charge(store, ACTOR, "CH1", "INV-AGAIN")
    assert excinfo.value.code == "invalid_transition"
    with pytest.raises(DomainError):
        charging_charges.void_charge(store, ACTOR, "CH1")
    summary = charging_charges.charge_summary(store, "ACME")
    assert summary["invoiced_cents"] == 181250
    assert summary["draft_cents"] == 0


def test_void_draft_charge_and_summary(store: Store, consent: dict[str, object]) -> None:
    _tariff(store)
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-04-01", 100.0)
    charging_charges.create_charge(store, ACTOR, "CH9", "TE1", "2026-04-01", "2026-04-30")
    voided = charging_charges.void_charge(store, ACTOR, "CH9")
    assert voided["status"] == "void"
    summary = charging_charges.charge_summary(store)
    assert summary["customer_code"] is None
    assert summary["void_cents"] == voided["total_cents"]
    assert charging_charges.list_charges(store, status="void")[0]["code"] == "CH9"
