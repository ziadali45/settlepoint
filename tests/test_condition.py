"""Condition grading: trend fit, remaining life, overview."""

from __future__ import annotations

import pytest

from settlepoint import assets, condition
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def blower(store: Store, plant: dict[str, object]) -> None:
    assets.create_asset(store, ACTOR, "BLOWER1", "NORTH", "Blower 1", "blower")


def test_remaining_life_projection(store: Store, blower: None) -> None:
    condition.record_assessment(store, ACTOR, "CA1", "BLOWER1", "2020-01-01", 1)
    condition.record_assessment(store, ACTOR, "CA2", "BLOWER1", "2022-01-01", 2)
    condition.record_assessment(store, ACTOR, "CA3", "BLOWER1", "2024-01-01", 3)
    result = condition.remaining_life(store, "BLOWER1", as_of="2024-01-01")
    assert result["assessments"] == 3
    assert result["latest_grade"] == 3
    assert result["latest_grade_label"] == "fair"
    assert result["degradation_per_year"] == pytest.approx(0.5, abs=0.01)
    assert result["fit_r_squared"] == pytest.approx(1.0, abs=0.01)
    assert result["remaining_years"] == pytest.approx(2.0, abs=0.05)
    assert result["projected_intervention_on"].startswith("2026-")
    assert result["partial"] is False


def test_remaining_life_partial_and_validation(store: Store, blower: None) -> None:
    result = condition.remaining_life(store, "BLOWER1")
    assert result["partial"] is True
    assert result["latest_grade"] is None
    with pytest.raises(DomainError):
        condition.record_assessment(store, ACTOR, "CA1", "BLOWER1", "2024-01-01", 6)
    with pytest.raises(DomainError):
        condition.record_assessment(store, ACTOR, "CA1", "MISSING", "2024-01-01", 3)
    condition.record_assessment(store, ACTOR, "CA1", "BLOWER1", "2024-01-01", 5)
    result = condition.remaining_life(store, "BLOWER1")
    assert result["partial"] is True
    assert result["latest_grade_label"] == "failed"


def test_condition_overview(store: Store, blower: None) -> None:
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Pump 1", "pump")
    condition.record_assessment(store, ACTOR, "CA1", "BLOWER1", "2024-01-01", 4)
    condition.record_assessment(store, ACTOR, "CA2", "BLOWER1", "2025-01-01", 5)
    overview = condition.condition_overview(store, "NORTH")
    assert overview["assets"] == 2
    assert overview["assessed"] == 1
    assert overview["unassessed"] == 1
    assert overview["poor_or_failed"] == ["BLOWER1"]
    assert overview["by_grade"]["5"] == 1
    history = condition.list_assessments(store, "BLOWER1")
    assert [row["grade"] for row in history] == [4, 5]
