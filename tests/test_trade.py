"""Trade-effluent consents: lifecycle, limits, discharges, compliance."""

from __future__ import annotations

import pytest

from settlepoint import billing, trade, trade_discharges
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


def test_record_discharge_flags_over_limit_flow(store: Store, plant: dict[str, object]) -> None:
    _consent(store)
    normal = trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-01", 420.0)
    assert normal["over_limit"] is False
    assert normal["utilisation_pct"] == 84.0
    over = trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-02", 610.0)
    assert over["over_limit"] is True
    rows = trade_discharges.list_discharges(store, "TE1")
    assert [bool(row["over_limit"]) for row in rows] == [False, True]
    with pytest.raises(DomainError) as exc:
        trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-02", 10.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError):
        trade_discharges.record_discharge(store, ACTOR, "TE1", "2029-01-01", 10.0)
    trade.set_consent_status(store, ACTOR, "TE1", "suspended")
    with pytest.raises(DomainError) as exc:
        trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-03", 10.0)
    assert exc.value.code == "invalid_transition"


def test_discharge_results_need_a_discharge_day(store: Store, plant: dict[str, object]) -> None:
    _consent(store)
    with pytest.raises(DomainError):
        trade_discharges.add_discharge_result(
            store, ACTOR, "TE1", "2026-03-01", "cod", 800.0, "mg/L"
        )
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-01", 420.0)
    result = trade_discharges.add_discharge_result(
        store, ACTOR, "TE1", "2026-03-01", "cod", 800.0, "mg/L"
    )
    assert result["value"] == 800.0
    with pytest.raises(DomainError) as exc:
        trade_discharges.add_discharge_result(
            store, ACTOR, "TE1", "2026-03-01", "cod", 700.0, "mg/L"
        )
    assert exc.value.code == "duplicate"
    rows = trade_discharges.list_discharges(store, "TE1")
    assert rows[0]["results"] == 1


def test_consent_compliance_reports_each_exceedance_kind(
    store: Store, plant: dict[str, object]
) -> None:
    _consent(store)
    trade.add_consent_limit(store, ACTOR, "TE1", "cod", 1000.0, "mg/L")
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-01", 420.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "cod", 800.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-01", "tss", 250.0, "mg/L")
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-03-02", 610.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-03-02", "cod", 1400.0, "mg/L")
    result = trade_discharges.consent_compliance(store, "TE1")
    assert result["discharge_days"] == 2
    assert result["total_flow_m3"] == 1030.0
    assert result["flow_violation_count"] == 1
    assert result["flow_violations"][0]["exceedance_m3"] == 110.0
    assert result["assessed_results"] == 2
    assert result["violation_count"] == 1
    assert result["violations"][0]["exceedance"] == 400.0
    assert result["unassessed_count"] == 1
    assert result["unassessed"][0]["parameter"] == "tss"
    assert result["compliant"] is False
    clean = trade_discharges.consent_compliance(
        store, "TE1", since="2026-03-01", until="2026-03-01"
    )
    assert clean["flow_violation_count"] == 0
