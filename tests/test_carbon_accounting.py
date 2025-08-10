"""Carbon accounting: factor registry, budgets, abatement, ledger."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import pytest

from settlepoint import (
    billing,
    carbon_factors,
    carbon_ledger,
    carbon_planning,
    carbon_reports,
    chemicals,
    csv_export,
    energy,
    plants,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    """March 2026: 20,000 kWh grid, 100 L diesel, 2,000 kWh solar."""
    energy.create_meter(store, ACTOR, "ELEC1", "NORTH", "Incomer", "electricity")
    energy.create_meter(store, ACTOR, "DSL1", "NORTH", "Standby diesel", "diesel")
    energy.create_meter(store, ACTOR, "SOL1", "NORTH", "Roof solar", "solar")
    for day in ("2026-03-01", "2026-03-02"):
        energy.record_reading(store, ACTOR, "ELEC1", day, 10000.0)
        energy.record_reading(store, ACTOR, "SOL1", day, 1000.0)
        billing.record_flow(store, ACTOR, "NORTH", day, 40000.0)
    energy.record_reading(store, ACTOR, "DSL1", "2026-03-01", 100.0)


def test_factor_registry_supersede_and_basis(store: Store, plant: dict[str, object]) -> None:
    carbon_factors.create_factor(store, ACTOR, "GRID26", "electricity", 0.5, "2026-01-01")
    with pytest.raises(DomainError) as overlap:
        carbon_factors.create_factor(store, ACTOR, "GRID26B", "electricity", 0.45, "2026-06-01")
    assert overlap.value.code == "conflict"
    new = carbon_factors.create_factor(
        store, ACTOR, "GRID26Q2", "electricity", 0.4, "2026-04-01", factor_supersedes="GRID26"
    )
    assert new["supersedes_code"] == "GRID26"
    old = carbon_factors.get_factor(store, "GRID26")
    assert (old["status"], old["effective_until"]) == ("superseded", "2026-03-31")
    march = carbon_factors.effective_factor(store, "electricity", "2026-03-15")
    assert (march["factor_kg_per_unit"], march["basis"], march["partial"]) == (
        0.5,
        "registry",
        False,
    )
    april = carbon_factors.effective_factor(store, "electricity", "2026-04-15")
    assert april["factor_code"] == "GRID26Q2"
    before = carbon_factors.effective_factor(store, "electricity", "2025-12-15")
    assert (before["factor_kg_per_unit"], before["basis"], before["partial"]) == (
        0.42,
        "default",
        True,
    )
    assert [f["code"] for f in carbon_factors.list_factors(store, "electricity")] == [
        "GRID26",
        "GRID26Q2",
    ]


def test_factor_validation_and_retire(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric chloride", "kg")
    with pytest.raises(DomainError) as missing:
        carbon_factors.create_factor(store, ACTOR, "CHEM1", "chemical", 1.2, "2026-01-01")
    assert missing.value.code == "invalid_input"
    with pytest.raises(DomainError):
        carbon_factors.create_factor(
            store, ACTOR, "GRID1", "electricity", 0.5, "2026-01-01", factor_chemical="FERRIC"
        )
    chem = carbon_factors.create_factor(
        store, ACTOR, "FERRIC26", "chemical", 1.2, "2026-01-01", factor_chemical="FERRIC"
    )
    assert chem["unit"] == "kg"
    carbon_factors.create_factor(store, ACTOR, "GAS26", "natural_gas", 1.9, "2026-01-01")
    retired = carbon_factors.retire_factor(store, ACTOR, "GAS26", "2026-12-31")
    assert retired["status"] == "retired"
    with pytest.raises(DomainError) as again:
        carbon_factors.retire_factor(store, ACTOR, "GAS26", "2027-01-31")
    assert again.value.code == "conflict"
    with pytest.raises(DomainError):
        carbon_factors.create_factor(store, ACTOR, "NEG", "diesel", -1.0, "2026-01-01")
    with pytest.raises(DomainError):
        carbon_factors.create_factor(store, None, "NOACTOR", "diesel", 2.0, "2026-01-01")


def test_budget_lifecycle_and_uniqueness(store: Store, plant: dict[str, object]) -> None:
    budget = carbon_planning.create_budget(
        store, ACTOR, "BUD26", "NORTH", 2026, 100000.0, budget_baseline_kg=125000.0
    )
    assert budget["reduction_vs_baseline_pct"] == 20.0
    assert budget["status"] == "draft"
    with pytest.raises(DomainError) as clash:
        carbon_planning.create_budget(store, ACTOR, "BUD26B", "NORTH", 2026, 90000.0)
    assert clash.value.code == "conflict"
    assert carbon_planning.set_budget_status(store, ACTOR, "BUD26", "active")["status"] == "active"
    with pytest.raises(DomainError):
        carbon_planning.set_budget_status(store, ACTOR, "BUD26", "draft")
    assert [b["code"] for b in carbon_planning.list_budgets(store, "NORTH", "active")] == ["BUD26"]
