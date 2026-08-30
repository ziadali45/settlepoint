"""Compliance statistics: percentile standard vs absolute limit."""

from __future__ import annotations

import pytest

from settlepoint import compliance, compliance_samples, compliance_stats
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def permit(store: Store, plant: dict[str, object]) -> None:
    compliance.create_permit(store, ACTOR, "PERMIT1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    compliance.add_permit_limit(store, ACTOR, "PERMIT1", "bod5", 25.0, "mg/L")
    values = [10.0] * 18 + [30.0, 40.0]
    for index, value in enumerate(values, 1):
        code = f"S{index}"
        compliance_samples.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"2026-03-{index:02d}T09:00:00+00:00", ACTOR
        )
        compliance_samples.add_result(store, ACTOR, code, "bod5", value, "mg/L")


def test_percentile_vs_absolute(store: Store, permit: None) -> None:
    result = compliance_stats.compliance_statistics(
        store, "PERMIT1", "bod5", percentile_standard=95.0, rolling_window=7
    )
    assert result["samples"] == 20
    assert result["reference_limit"] == 25.0
    assert result["absolute_exceedances"] == 2
    assert result["compliance_rate_pct"] == 90.0
    assert result["maximum"] == 40.0
    assert result["mean"] == 12.5
    # 95th percentile sits between the two exceedances: not compliant.
    assert result["percentile_compliant"] is False
    assert result["rolling_breaches"] == 0
    assert result["partial"] is False


def test_rolling_means_and_validation(store: Store, permit: None) -> None:
    assert compliance_stats.rolling_means([1.0, 2.0, 3.0, 4.0], 2) == [1.5, 2.5, 3.5]
    assert compliance_stats.rolling_means([1.0], 7) == []
    with pytest.raises(DomainError):
        compliance_stats.rolling_means([1.0], 0)
    with pytest.raises(DomainError):
        compliance_stats.compliance_statistics(store, "PERMIT1", "bod5", percentile_standard=100.0)
    partial = compliance_stats.compliance_statistics(store, "PERMIT1", "tss")
    assert partial["partial"] is True
    assert partial["samples"] == 0
