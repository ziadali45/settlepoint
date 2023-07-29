"""Budgets: variance, overspend, unbudgeted spend, credits."""

from __future__ import annotations

import pytest

from settlepoint import budgets
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_variance_report(store: Store, plant: dict[str, object]) -> None:
    budgets.set_budget(store, ACTOR, "B1", "NORTH", "chemicals", "2026-03", 100000)
    budgets.set_budget(store, ACTOR, "B2", "NORTH", "energy", "2026-03", 50000)
    budgets.record_actual(store, ACTOR, "A1", "NORTH", "chemicals", "2026-03-05", 70000)
    budgets.record_actual(store, ACTOR, "A2", "NORTH", "chemicals", "2026-03-20", 45000)
    budgets.record_actual(store, ACTOR, "A3", "NORTH", "energy", "2026-03-10", 40000)
    budgets.record_actual(store, ACTOR, "A4", "NORTH", "energy", "2026-03-25", -5000)
    budgets.record_actual(store, ACTOR, "A5", "NORTH", "other", "2026-03-15", 3000)
    report = budgets.variance_report(store, "NORTH", "2026-03")
    by_category = {row["category"]: row for row in report["categories"]}
    assert by_category["chemicals"]["spent_cents"] == 115000
    assert by_category["chemicals"]["variance_cents"] == -15000
    assert by_category["chemicals"]["overspent"] is True
    assert by_category["energy"]["spent_cents"] == 35000
    assert by_category["energy"]["spent_pct"] == 70.0
    assert by_category["other"]["unbudgeted"] is True
    assert report["total_budget_cents"] == 150000
    assert report["total_spent_cents"] == 153000
    assert report["overspent_categories"] == ["chemicals"]
    assert report["unbudgeted_categories"] == ["other"]
    assert report["partial"] is False


def test_budget_validation(store: Store, plant: dict[str, object]) -> None:
    budgets.set_budget(store, ACTOR, "B1", "NORTH", "chemicals", "2026-03", 1000)
    with pytest.raises(DomainError):
        budgets.set_budget(store, ACTOR, "B2", "NORTH", "chemicals", "2026-03", 2000)
    with pytest.raises(DomainError):
        budgets.set_budget(store, ACTOR, "B3", "NORTH", "chemicals", "2026-13", 2000)
    with pytest.raises(DomainError):
        budgets.record_actual(store, ACTOR, "A1", "NORTH", "chemicals", "2026-03-01", 0)
    empty = budgets.variance_report(store, "NORTH", "2026-04")
    assert empty["partial"] is True
    assert empty["categories"] == []


def test_actuals_do_not_leak_across_months(store: Store, plant: dict[str, object]) -> None:
    budgets.set_budget(store, ACTOR, "B1", "NORTH", "energy", "2026-03", 10000)
    budgets.record_actual(store, ACTOR, "A1", "NORTH", "energy", "2026-02-28", 9000)
    budgets.record_actual(store, ACTOR, "A2", "NORTH", "energy", "2026-04-01", 8000)
    report = budgets.variance_report(store, "NORTH", "2026-03")
    assert report["total_spent_cents"] == 0
    assert report["categories"][0]["spent_pct"] == 0.0
