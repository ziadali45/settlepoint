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
