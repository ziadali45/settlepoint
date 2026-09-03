"""Permits, samples, lab results, compliance and removal efficiency."""

from __future__ import annotations

import pytest

from settlepoint import compliance, compliance_samples
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _permit_with_limit(store: Store) -> None:
    compliance.create_permit(
        store, ACTOR, "PER1", "NORTH", "Environment Agency", "2026-01-01", "2030-12-31"
    )
    compliance.add_permit_limit(store, ACTOR, "PER1", "bod5", 25.0, "mg/L")
    compliance.add_permit_limit(store, ACTOR, "PER1", "tss", 35.0, "mg/L")


def _effluent(store: Store, code: str, at: str, bod5: float) -> None:
    compliance_samples.create_sample(store, ACTOR, code, "NORTH", "effluent", at, "sam")
    compliance_samples.add_result(store, ACTOR, code, "bod5", bod5, "mg/L", "SM5210")


def test_permit_dates_validated(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        compliance.create_permit(
            store, ACTOR, "PER1", "NORTH", "Agency", "2030-01-01", "2026-01-01"
        )


def test_limit_unit_and_duplicate_rules(store: Store, plant: dict[str, object]) -> None:
    _permit_with_limit(store)
    with pytest.raises(DomainError):
        compliance.add_permit_limit(store, ACTOR, "PER1", "cod", 125.0, "NTU")
    with pytest.raises(DomainError) as exc:
        compliance.add_permit_limit(store, ACTOR, "PER1", "bod5", 20.0, "mg/L")
    assert exc.value.code == "duplicate"
    assert len(compliance.list_permit_limits(store, "PER1")) == 2


def test_ph_bounds(store: Store, plant: dict[str, object]) -> None:
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T08:00:00Z", "sam"
    )
    with pytest.raises(DomainError):
        compliance_samples.add_result(store, ACTOR, "S1", "ph", 15.0, "pH")
    assert compliance_samples.add_result(store, ACTOR, "S1", "ph", 7.2, "pH")["value"] == 7.2


def test_compliant_effluent(store: Store, plant: dict[str, object]) -> None:
    _permit_with_limit(store)
    _effluent(store, "S1", "2026-03-01T08:00:00Z", 12.0)
    result = compliance_samples.compliance_check(store, "NORTH")
    assert result["compliant"] is True
    assert result["assessed"] == 1
    assert result["violation_count"] == 0


def test_violation_reports_exceedance(store: Store, plant: dict[str, object]) -> None:
    _permit_with_limit(store)
    _effluent(store, "S1", "2026-03-01T08:00:00Z", 40.0)
    result = compliance_samples.compliance_check(store, "NORTH")
    assert result["compliant"] is False
    violation = result["violations"][0]
    assert violation["exceedance"] == 15.0
    assert violation["exceedance_pct"] == 60.0
    assert violation["permit_code"] == "PER1"


def test_result_without_limit_is_unassessed_not_compliant(
    store: Store, plant: dict[str, object]
) -> None:
    _permit_with_limit(store)
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "effluent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "S1", "cod", 80.0, "mg/L")
    result = compliance_samples.compliance_check(store, "NORTH")
    assert result["unassessed_count"] == 1
    assert result["compliant"] is False


def test_influent_results_not_assessed_against_permit(
    store: Store, plant: dict[str, object]
) -> None:
    _permit_with_limit(store)
    compliance_samples.create_sample(
        store, ACTOR, "S1", "NORTH", "influent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "S1", "bod5", 300.0, "mg/L")
    result = compliance_samples.compliance_check(store, "NORTH")
    assert result["assessed"] == 0
    assert result["violation_count"] == 0


def test_removal_efficiency(store: Store, plant: dict[str, object]) -> None:
    compliance_samples.create_sample(
        store, ACTOR, "IN1", "NORTH", "influent", "2026-03-01T08:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "IN1", "bod5", 200.0, "mg/L")
    _effluent(store, "OUT1", "2026-03-01T09:00:00Z", 10.0)
    result = compliance_samples.removal_efficiency(store, "NORTH", "bod5")
    assert result["influent_mean"] == 200.0
    assert result["effluent_mean"] == 10.0
    assert result["removal_pct"] == 95.0


def test_removal_without_data_is_none(store: Store, plant: dict[str, object]) -> None:
    result = compliance_samples.removal_efficiency(store, "NORTH", "cod")
    assert result["removal_pct"] is None
    assert result["influent_count"] == 0


def test_sample_list_counts_results(store: Store, plant: dict[str, object]) -> None:
    _effluent(store, "S1", "2026-03-01T08:00:00Z", 12.0)
    rows = compliance_samples.list_samples(store, "NORTH")
    assert rows[0]["result_count"] == 1
    with pytest.raises(DomainError):
        compliance_samples.list_samples(store, limit=0)


def test_overlapping_permits_count_result_once(store: Store, plant: dict[str, object]) -> None:
    _permit_with_limit(store)
    compliance.create_permit(store, ACTOR, "PER2", "NORTH", "Agency", "2026-01-01", "2030-12-31")
    compliance.add_permit_limit(store, ACTOR, "PER2", "bod5", 10.0, "mg/L")
    _effluent(store, "S1", "2026-03-01T08:00:00Z", 12.0)
    result = compliance_samples.compliance_check(store, "NORTH")
    # Most stringent limit (10) governs; the result is assessed once.
    assert result["assessed"] == 1
    assert result["violation_count"] == 1
    assert result["violations"][0]["permit_code"] == "PER2"
