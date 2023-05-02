"""Operator certifications: expiry, qualified operators."""

from __future__ import annotations

import pytest

from settlepoint import certifications, people
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _operator(store: Store) -> None:
    people.create_operator(store, ACTOR, "OP1", "Omar Operator", "senior")


def test_create_and_list_certification(store: Store) -> None:
    _operator(store)
    cert = certifications.create_certification(
        store, ACTOR, "CERT1", "OP1", "confined_space", "2026-01-01", "2028-01-01", "Safety Board"
    )
    assert cert["kind"] == "confined_space"
    rows = certifications.list_certifications(store, operator_code="OP1")
    assert rows[0]["operator_name"] == "Omar Operator"
    with pytest.raises(DomainError) as exc:
        certifications.create_certification(
            store, ACTOR, "CERT1", "OP1", "first_aid", "2026-01-01", "2027-01-01"
        )
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError):
        certifications.create_certification(
            store, ACTOR, "CERT2", "OP1", "first_aid", "2027-01-01", "2026-01-01"
        )
