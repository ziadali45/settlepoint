"""Permit renewals and operator certifications."""

from __future__ import annotations

import pytest

from settlepoint import compliance, renewals
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _permit(store: Store) -> None:
    compliance.create_permit(
        store, ACTOR, "PER1", "NORTH", "Environment Agency", "2026-01-01", "2027-12-31"
    )


def test_create_renewal_rules(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    renewal = renewals.create_renewal(store, ACTOR, "REN1", "PER1", "2030-12-31")
    assert renewal["status"] == "draft"
    rows = renewals.list_renewals(store, permit_code="PER1")
    assert rows[0]["current_expires_on"] == "2027-12-31"
    with pytest.raises(DomainError) as exc:
        renewals.create_renewal(store, ACTOR, "REN2", "PER1", "2031-12-31")
    assert exc.value.code == "conflict"


def test_renewal_must_extend_expiry(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    with pytest.raises(DomainError) as exc:
        renewals.create_renewal(store, ACTOR, "REN1", "PER1", "2027-12-31")
    assert exc.value.code == "invalid_input"


def test_renewal_approval_extends_permit(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    renewals.create_renewal(store, ACTOR, "REN1", "PER1", "2030-12-31")
    with pytest.raises(DomainError) as exc:
        renewals.transition_renewal(store, ACTOR, "REN1", "approved")
    assert exc.value.code == "invalid_transition"
    submitted = renewals.transition_renewal(store, ACTOR, "REN1", "submitted", on_date="2027-06-01")
    assert submitted["submitted_on"] == "2027-06-01"
    approved = renewals.transition_renewal(
        store, ACTOR, "REN1", "approved", on_date="2027-09-01", note="granted"
    )
    assert approved["decision_on"] == "2027-09-01"
    assert approved["permit_expires_on"] == "2030-12-31"
    assert compliance.get_permit(store, "PER1")["expires_on"] == "2030-12-31"


def test_permits_expiring_with_open_renewal(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    rows = renewals.permits_expiring(store, within_days=365, as_of="2027-06-01")
    assert [(row["code"], row["days_left"], row["open_renewal"]) for row in rows] == [
        ("PER1", 213, None)
    ]
    renewals.create_renewal(store, ACTOR, "REN1", "PER1", "2030-12-31")
    rows = renewals.permits_expiring(store, within_days=365, as_of="2027-06-01")
    assert rows[0]["open_renewal"] == "REN1"
    assert renewals.permits_expiring(store, within_days=30, as_of="2027-06-01") == []
