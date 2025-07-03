"""Trade-charging depth: campaigns, adjustment notes, reconciliations."""

from __future__ import annotations

import pytest

from settlepoint import billing, charging, trade, trade_charging
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

SUPERVISOR = "sue"


@pytest.fixture()
def consent(store: Store, plant: dict[str, object]) -> dict[str, object]:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    return trade.create_consent(
        store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2026-12-31", 500.0
    )


def seed_charge(store: Store) -> dict[str, object]:
    """March charge: 1000 m3, BOD 380 kg, SS 300 kg, total 181250."""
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
    trade.record_discharge(store, ACTOR, "TE1", "2026-03-01", 400.0)
    trade.record_discharge(store, ACTOR, "TE1", "2026-03-02", 600.0)
    trade.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "bod5", 200.0, "mg/L")
    trade.add_discharge_result(store, ACTOR, "TE1", "2026-03-02", "bod5", 500.0, "mg/L")
    trade.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "tss", 300.0, "mg/L")
    return charging.create_charge(store, ACTOR, "CH1", "TE1", "2026-03-01", "2026-03-31")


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
