"""Trade-charging depth: campaigns, adjustment notes, reconciliations."""

from __future__ import annotations

import pytest

from settlepoint import (
    billing,
    charging_charges,
    trade,
    trade_adjustments,
    trade_charging,
    trade_charging_strength,
    trade_discharges,
    trade_reconciliations,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_charging import _discharges, _tariff

SUPERVISOR = "sue"


@pytest.fixture()
def consent(store: Store, plant: dict[str, object]) -> dict[str, object]:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    return trade.create_consent(
        store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2026-12-31", 500.0
    )


def seed_charge(store: Store) -> dict[str, object]:
    """March charge: 1000 m3, BOD 380 kg, SS 300 kg, total 181250."""
    _tariff(store)
    _discharges(store)
    return charging_charges.create_charge(store, ACTOR, "CH1", "TE1", "2026-03-01", "2026-03-31")


def test_campaign_plan_samples_and_progress(store: Store, consent: dict[str, object]) -> None:
    campaign = trade_charging.create_campaign(
        store, ACTOR, "CAMP1", "TE1", "2026-03-01", "2026-03-31", 3
    )
    assert campaign["status"] == "planned"
    assert campaign["sample_kind"] == "composite"
    assert campaign["missing_samples"] == 3
    with pytest.raises(DomainError) as excinfo:
        trade_charging.record_sample(
            store, ACTOR, "S0", "CAMP1", "2026-03-05", 4, 24.0, sample_bod_mg_l=300.0
        )
    assert excinfo.value.code == "invalid_input"
    trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "active")
    trade_charging.record_sample(
        store,
        ACTOR,
        "S1",
        "CAMP1",
        "2026-03-05",
        4,
        24.0,
        sample_bod_mg_l=200.0,
        sample_ss_mg_l=300.0,
    )
    trade_charging.record_sample(
        store,
        ACTOR,
        "S2",
        "CAMP1",
        "2026-03-12",
        2,
        12.0,
        sample_bod_mg_l=500.0,
        sample_ss_mg_l=600.0,
    )
    progress = trade_charging.campaign_progress(store, "CAMP1")
    assert progress["taken_samples"] == 2
    assert progress["missing_samples"] == 1
    assert progress["coverage_pct"] == 66.67
    # Aliquot-weighted: BOD (200*4 + 500*2) / 6, SS (300*4 + 600*2) / 6.
    assert progress["mean_bod_mg_l"] == 300.0
    assert progress["mean_ss_mg_l"] == 400.0
    assert progress["latest_sampled_on"] == "2026-03-12"
    assert progress["plan_met"] is False
    assert progress["partial"] is True
    with pytest.raises(DomainError) as excinfo:
        trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "complete")
    assert excinfo.value.code == "invalid_input"
    trade_charging.record_sample(
        store, ACTOR, "S3", "CAMP1", "2026-03-19", 4, 24.0, sample_bod_mg_l=320.0
    )
    done = trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "complete")
    assert done["status"] == "complete"
    assert done["missing_samples"] == 0
    assert [row["code"] for row in trade_charging.list_samples(store, "CAMP1")] == [
        "S1",
        "S2",
        "S3",
    ]
    assert trade_charging.list_campaigns(store, "TE1", "complete")[0]["taken_samples"] == 3


def test_campaign_and_sample_validation(store: Store, consent: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        trade_charging.create_campaign(store, ACTOR, "CX", "TE1", "2025-12-01", "2026-01-31", 2)
    with pytest.raises(DomainError):
        trade_charging.create_campaign(store, ACTOR, "CX", "TE1", "2026-03-01", "2026-03-31", 0)
    with pytest.raises(DomainError) as excinfo:
        trade_charging.create_campaign(
            store, ACTOR, "CX", "TE1", "2026-03-01", "2026-03-31", 2, "bucket"
        )
    assert excinfo.value.code == "invalid_input"
    trade_charging.create_campaign(store, ACTOR, "CAMP1", "TE1", "2026-03-01", "2026-03-31", 2)
    with pytest.raises(DomainError) as excinfo:
        trade_charging.create_campaign(store, ACTOR, "CAMP2", "TE1", "2026-03-01", "2026-03-31", 2)
    assert excinfo.value.code == "duplicate"
    trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "active")
    with pytest.raises(DomainError):
        trade_charging.record_sample(
            store, ACTOR, "S1", "CAMP1", "2026-04-01", 4, 24.0, sample_bod_mg_l=100.0
        )
    with pytest.raises(DomainError):
        trade_charging.record_sample(
            store, ACTOR, "S1", "CAMP1", "2026-03-05", 1, 0.0, sample_bod_mg_l=100.0
        )
    with pytest.raises(DomainError):
        trade_charging.record_sample(store, ACTOR, "S1", "CAMP1", "2026-03-05", 4, 24.0)
    with pytest.raises(DomainError):
        trade_charging.record_sample(
            store, ACTOR, "S1", "CAMP1", "2026-03-05", 4, 24.0, sample_bod_mg_l=-1.0
        )
    trade_charging.record_sample(
        store, ACTOR, "S1", "CAMP1", "2026-03-05", 4, 24.0, sample_ss_mg_l=250.0
    )
    rejected = trade_charging.set_sample_status(store, ACTOR, "S1", "rejected")
    assert rejected["status"] == "rejected"
    progress = trade_charging.campaign_progress(store, "CAMP1")
    assert progress["taken_samples"] == 0
    assert progress["rejected_samples"] == 1
    assert progress["mean_ss_mg_l"] is None
    with pytest.raises(DomainError) as excinfo:
        trade_charging.set_sample_status(store, ACTOR, "S1", "taken")
    assert excinfo.value.code == "invalid_transition"
    cancelled = trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "cancelled")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(DomainError):
        trade_charging.get_campaign(store, "NOPE")


def test_grab_campaign_and_strength_profile(store: Store, consent: dict[str, object]) -> None:
    seed_charge(store)
    trade_charging.create_campaign(
        store, ACTOR, "GRAB1", "TE1", "2026-03-01", "2026-03-31", 1, "grab"
    )
    trade_charging.set_campaign_status(store, SUPERVISOR, "GRAB1", "active")
    with pytest.raises(DomainError):
        trade_charging.record_sample(
            store, ACTOR, "G0", "GRAB1", "2026-03-03", 2, 4.0, sample_bod_mg_l=100.0
        )
    trade_charging.record_sample(
        store,
        ACTOR,
        "G1",
        "GRAB1",
        "2026-03-03",
        1,
        0.0,
        sample_bod_mg_l=260.0,
        sample_ss_mg_l=340.0,
    )
    profile = trade_charging_strength.strength_profile(store, "TE1", "2026-03-01", "2026-03-31")
    assert profile["campaign_samples"] == 1
    assert profile["campaign_mean_bod_mg_l"] == 260.0
    assert profile["result_mean_bod_mg_l"] == 350.0
    assert profile["result_mean_ss_mg_l"] == 300.0
    assert profile["latest_strength_on"] == "2026-03-03"
    assert profile["partial"] is False
    empty = trade_charging_strength.strength_profile(store, "TE1", "2026-06-01", "2026-06-30")
    assert empty["latest_strength_on"] is None
    assert empty["partial"] is True


def test_adjustment_lifecycle_and_effective_total(store: Store, consent: dict[str, object]) -> None:
    seed_charge(store)
    note = trade_adjustments.create_adjustment(
        store, ACTOR, "ADJ1", "CH1", "credit", "meter_error", 1250
    )
    assert note["status"] == "draft"
    assert note["amount"] == "12.50"
    assert note["customer_code"] == "ACME"
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.transition_adjustment(store, ACTOR, "ADJ1", "approved")
    assert excinfo.value.code == "invalid_input"
    approved = trade_adjustments.transition_adjustment(store, SUPERVISOR, "ADJ1", "approved")
    assert approved["decided_by"] == SUPERVISOR
    pending = trade_adjustments.effective_charge(store, "CH1")
    assert pending["effective_cents"] == 181250
    assert pending["approved_pending_cents"] == 1250
    assert pending["partial"] is True
    applied = trade_adjustments.transition_adjustment(
        store, SUPERVISOR, "ADJ1", "applied", "2026-04-02"
    )
    assert applied["applied_on"] == "2026-04-02"
    assert applied["effective"]["effective_cents"] == 180000
    assert applied["effective"]["effective"] == "1800.00"
    debit = trade_adjustments.create_adjustment(
        store, ACTOR, "ADJ2", "CH1", "debit", "late_sample", 500
    )
    assert debit["kind"] == "debit"
    trade_adjustments.transition_adjustment(store, SUPERVISOR, "ADJ2", "approved")
    trade_adjustments.transition_adjustment(store, SUPERVISOR, "ADJ2", "applied")
    effective = trade_adjustments.effective_charge(store, "CH1")
    assert effective["applied_credit_cents"] == 1250
    assert effective["applied_debit_cents"] == 500
    assert effective["effective_cents"] == 180500
    assert effective["partial"] is False
    listed = trade_adjustments.list_adjustments(store, "CH1", "applied")
    assert [row["code"] for row in listed] == ["ADJ1", "ADJ2"]
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.transition_adjustment(store, SUPERVISOR, "ADJ1", "void")
    assert excinfo.value.code == "invalid_transition"


def test_adjustment_validation_and_rejection(store: Store, consent: dict[str, object]) -> None:
    seed_charge(store)
    with pytest.raises(DomainError):
        trade_adjustments.create_adjustment(store, ACTOR, "A0", "CH1", "credit", "goodwill", 0)
    with pytest.raises(DomainError):
        trade_adjustments.create_adjustment(store, ACTOR, "A0", "CH1", "refund", "goodwill", 10)
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.create_adjustment(store, ACTOR, "A0", "CH1", "credit", "goodwill", 181251)
    assert excinfo.value.code == "invalid_input"
    trade_adjustments.create_adjustment(store, ACTOR, "A1", "CH1", "credit", "goodwill", 180000)
    trade_adjustments.create_adjustment(store, ACTOR, "A2", "CH1", "credit", "goodwill", 180000)
    for code in ("A1", "A2"):
        trade_adjustments.transition_adjustment(store, SUPERVISOR, code, "approved")
    trade_adjustments.transition_adjustment(store, SUPERVISOR, "A1", "applied")
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.transition_adjustment(store, SUPERVISOR, "A2", "applied")
    assert excinfo.value.code == "invalid_input"
    voided = trade_adjustments.transition_adjustment(store, SUPERVISOR, "A2", "void")
    assert voided["status"] == "void"
    trade_adjustments.create_adjustment(store, ACTOR, "A3", "CH1", "debit", "other", 100)
    rejected = trade_adjustments.transition_adjustment(store, SUPERVISOR, "A3", "rejected")
    assert rejected["status"] == "rejected"
    charging_charges.create_charge(store, ACTOR, "CHV", "TE1", "2026-04-01", "2026-04-30")
    charging_charges.void_charge(store, ACTOR, "CHV")
    with pytest.raises(DomainError):
        trade_adjustments.create_adjustment(store, ACTOR, "A4", "CHV", "credit", "other", 100)
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.get_adjustment(store, "NOPE")
    assert excinfo.value.code == "not_found"


def test_reconciliation_freezes_variance(store: Store, consent: dict[str, object]) -> None:
    seed_charge(store)
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-03", 100.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-03", "bod5", 100.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-03", "tss", 200.0, "mg/L")
    recon = trade_reconciliations.create_reconciliation(store, ACTOR, "REC1", "CH1")
    assert recon["status"] == "open"
    assert recon["estimated_cents"] == 181250
    assert recon["actual_cents"] == 190375
    assert recon["variance_cents"] == 9125
    assert recon["variance"] == "91.25"
    assert recon["volume_variance_m3"] == 100.0
    assert recon["volume_variance_pct"] == 10.0
    assert recon["bod_variance_pct"] == 2.63
    assert recon["ss_variance_pct"] == 2.67
    assert recon["partial"] is False
    with pytest.raises(DomainError) as excinfo:
        trade_reconciliations.create_reconciliation(store, ACTOR, "REC2", "CH1")
    assert excinfo.value.code == "duplicate"
    disputed = trade_reconciliations.transition_reconciliation(
        store, SUPERVISOR, "REC1", "disputed"
    )
    assert disputed["status"] == "disputed"
    accepted = trade_reconciliations.transition_reconciliation(
        store, SUPERVISOR, "REC1", "accepted"
    )
    assert accepted["status"] == "accepted"
    closed = trade_reconciliations.transition_reconciliation(store, SUPERVISOR, "REC1", "closed")
    assert closed["status"] == "closed"
    assert [r["code"] for r in trade_reconciliations.list_reconciliations(store, "TE1")] == ["REC1"]
    with pytest.raises(DomainError) as excinfo:
        trade_reconciliations.transition_reconciliation(store, SUPERVISOR, "REC1", "open")
    assert excinfo.value.code == "invalid_transition"


def test_empty_campaign_progress_and_frozen_samples(
    store: Store, consent: dict[str, object]
) -> None:
    seed_charge(store)
    trade_charging.create_campaign(store, ACTOR, "CAMP1", "TE1", "2026-03-01", "2026-03-31", 1)
    progress = trade_charging.campaign_progress(store, "CAMP1")
    assert progress["taken_samples"] == 0
    assert progress["mean_bod_mg_l"] is None
    assert progress["latest_sampled_on"] is None
    trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "active")
    trade_charging.record_sample(
        store, ACTOR, "S1", "CAMP1", "2026-03-05", 4, 24.0, sample_bod_mg_l=300.0
    )
    trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP1", "complete")
    with pytest.raises(DomainError):
        trade_charging.set_sample_status(store, ACTOR, "S1", "rejected")
    charging_charges.create_charge(store, ACTOR, "CHV", "TE1", "2026-04-01", "2026-04-30")
    charging_charges.void_charge(store, ACTOR, "CHV")
    with pytest.raises(DomainError):
        trade_reconciliations.create_reconciliation(store, ACTOR, "RECV", "CHV")
    with pytest.raises(DomainError) as excinfo:
        trade_charging.create_campaign(store, ACTOR, "CAMP1", "TE1", "2026-04-01", "2026-04-30", 1)
    assert excinfo.value.code == "duplicate"
    trade_charging.create_campaign(store, ACTOR, "CAMP2", "TE1", "2026-04-01", "2026-04-30", 2)
    trade_charging.set_campaign_status(store, SUPERVISOR, "CAMP2", "active")
    with pytest.raises(DomainError):
        trade_charging.record_sample(
            store, ACTOR, "S2", "CAMP2", "2026-04-05", 4, 200.0, sample_bod_mg_l=100.0
        )
    trade_charging.record_sample(
        store, ACTOR, "S2", "CAMP2", "2026-04-05", 4, 24.0, sample_bod_mg_l=100.0
    )
    with pytest.raises(DomainError) as excinfo:
        trade_charging.record_sample(
            store, ACTOR, "S2", "CAMP2", "2026-04-06", 4, 24.0, sample_bod_mg_l=100.0
        )
    assert excinfo.value.code == "duplicate"
    trade_adjustments.create_adjustment(store, ACTOR, "ADJX", "CH1", "debit", "other", 100)
    with pytest.raises(DomainError) as excinfo:
        trade_adjustments.create_adjustment(store, ACTOR, "ADJX", "CH1", "debit", "other", 100)
    assert excinfo.value.code == "duplicate"
    trade_reconciliations.create_reconciliation(store, ACTOR, "RECX", "CH1")
    charging_charges.create_charge(store, ACTOR, "CHZ", "TE1", "2026-05-01", "2026-05-31")
    with pytest.raises(DomainError) as excinfo:
        trade_reconciliations.create_reconciliation(store, ACTOR, "RECX", "CHZ")
    assert excinfo.value.code == "duplicate"
    empty = trade_reconciliations.create_reconciliation(store, ACTOR, "RECZ", "CHZ")
    assert empty["volume_variance_pct"] == 0.0
    assert empty["partial"] is True
