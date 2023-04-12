"""Trade-effluent consents: lifecycle, limits, discharges, compliance."""

from __future__ import annotations

import pytest

from settlepoint import billing, trade
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _consent(store: Store) -> dict[str, object]:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    return trade.create_consent(
        store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2028-12-31", 500.0
    )


def test_create_and_list_consent(store: Store, plant: dict[str, object]) -> None:
    consent = _consent(store)
    assert consent["status"] == "active"
    assert consent["max_daily_flow_m3"] == 500.0
    rows = trade.list_consents(store, customer_code="ACME")
    assert [row["code"] for row in rows] == ["TE1"]
    assert rows[0]["limits"] == 0
    assert trade.list_consents(store, plant_code="NORTH", status="suspended") == []


def test_consent_rejects_bad_term_and_duplicate(store: Store, plant: dict[str, object]) -> None:
    _consent(store)
    with pytest.raises(DomainError) as exc:
        trade.create_consent(store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2027-01-01", 1)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        trade.create_consent(store, ACTOR, "TE2", "ACME", "NORTH", "2027-01-01", "2026-01-01", 1)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        trade.create_consent(store, ACTOR, "TE2", "ACME", "NORTH", "2026-01-01", "2027-01-01", 0)


def test_consent_status_transitions(store: Store, plant: dict[str, object]) -> None:
    _consent(store)
    assert trade.set_consent_status(store, ACTOR, "TE1", "suspended")["status"] == "suspended"
    assert trade.set_consent_status(store, ACTOR, "TE1", "active")["status"] == "active"
    trade.set_consent_status(store, ACTOR, "TE1", "revoked")
    with pytest.raises(DomainError) as exc:
        trade.set_consent_status(store, ACTOR, "TE1", "active")
    assert exc.value.code == "invalid_transition"


def test_consent_limits(store: Store, plant: dict[str, object]) -> None:
    _consent(store)
    trade.add_consent_limit(store, ACTOR, "TE1", "cod", 1000.0, "mg/L")
    trade.add_consent_limit(store, ACTOR, "TE1", "bod5", 400.0, "mg/L")
    limits = trade.list_consent_limits(store, "TE1")
    assert [(row["parameter"], row["limit_value"]) for row in limits] == [
        ("bod5", 400.0),
        ("cod", 1000.0),
    ]
    with pytest.raises(DomainError) as exc:
        trade.add_consent_limit(store, ACTOR, "TE1", "cod", 900.0, "mg/L")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError):
        trade.add_consent_limit(store, ACTOR, "TE1", "ph", 15.0, "pH")
    with pytest.raises(DomainError):
        trade.add_consent_limit(store, ACTOR, "TE1", "tss", 300.0, "NTU")
