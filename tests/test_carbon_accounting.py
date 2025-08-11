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


def test_project_payback_and_realised_savings(store: Store, plant: dict[str, object]) -> None:
    project = carbon_planning.create_project(
        store,
        ACTOR,
        "AB1",
        "NORTH",
        "Blower VSD",
        "energy_efficiency",
        12000.0,
        project_capex="12000.00",
        project_expected_saving_per_year="4000.00",
        project_starts_on="2026-01-01",
    )
    assert project["payback_years"] == 3.0
    assert project["cost_per_kg_year_cents"] == 100.0
    with pytest.raises(DomainError) as early:
        carbon_planning.record_saving(store, ACTOR, "SAV1", "AB1", "2026-03", 900.0)
    assert early.value.code == "conflict"
    carbon_planning.set_project_status(store, ACTOR, "AB1", "approved")
    carbon_planning.set_project_status(store, ACTOR, "AB1", "in_progress")
    saving = carbon_planning.record_saving(
        store, ACTOR, "SAV1", "AB1", "2026-03", 900.0, saving_amount="250.00"
    )
    assert saving["expected_monthly_kg"] == 1000.0
    assert saving["realised_vs_expected_pct"] == 90.0
    with pytest.raises(DomainError):
        carbon_planning.record_saving(store, ACTOR, "SAV2", "AB1", "2026-03", 100.0)
    shown = carbon_planning.get_project(store, "AB1")
    assert (shown["realised_kg"], shown["realised_saving_cents"]) == (900.0, 25000)
    assert shown["capex_recovered_pct"] == 2.1
    assert len(carbon_planning.list_savings(store, "AB1")) == 1
    assert [p["code"] for p in carbon_planning.list_projects(store, "NORTH")] == ["AB1"]
    with pytest.raises(DomainError):
        carbon_planning.set_project_status(store, ACTOR, "AB1", "complete")
    done = carbon_planning.set_project_status(
        store, ACTOR, "AB1", "complete", project_completed_on="2026-06-30"
    )
    assert done["completed_on"] == "2026-06-30"


def test_scope_report_split_and_factor_basis(store: Store, seeded: None) -> None:
    report = carbon_ledger.scope_report(store, "NORTH", "2026-03-01", "2026-03-31")
    assert report["purchased_electricity_kg"] == 8400.0
    assert report["direct_fuels_kg"] == 268.0
    assert report["chemical_embodied_kg"] == 0.0
    assert report["total_kg"] == 8668.0
    assert report["avoided_kg"] == 840.0
    assert report["kg_co2e_per_m3"] == round(8668.0 / 80000.0, 6)
    assert report["default_factor_kinds"] == ["diesel", "electricity", "solar"]
    assert report["partial"] is True  # flow recorded on 2 of 31 days
    carbon_factors.create_factor(store, ACTOR, "GRID26", "electricity", 0.5, "2026-01-01")
    pinned = carbon_ledger.scope_report(store, "NORTH", "2026-03-01", "2026-03-31")
    assert pinned["purchased_electricity_kg"] == 10000.0
    assert pinned["avoided_kg"] == 1000.0
    assert pinned["default_factor_kinds"] == ["diesel", "solar"]
    grid_line = next(line for line in pinned["lines"] if line["source_kind"] == "electricity")
    assert (grid_line["factor_code"], grid_line["basis"]) == ("GRID26", "registry")


def test_chemical_embodied_missing_then_pinned(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric chloride", "kg")
    chemicals.receive_stock(store, ACTOR, "NORTH", "FERRIC", 500.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FERRIC", 100.0)
    today = date.today().isoformat()
    missing = carbon_ledger.scope_report(store, "NORTH", today, today)
    assert missing["missing_chemical_factors"] == ["FERRIC"]
    assert missing["chemical_embodied_kg"] == 0.0
    assert missing["partial"] is True
    carbon_factors.create_factor(
        store, ACTOR, "FERRIC26", "chemical", 1.2, "2020-01-01", factor_chemical="FERRIC"
    )
    pinned = carbon_ledger.scope_report(store, "NORTH", today, today)
    assert pinned["chemical_embodied_kg"] == 120.0
    assert pinned["missing_chemical_factors"] == []


def test_ledger_close_freeze_and_restate(store: Store, seeded: None) -> None:
    frozen = carbon_ledger.close_ledger_month(store, ACTOR, "LED26-03", "NORTH", "2026-03")
    assert frozen["total_kg"] == 8668.0
    assert frozen["partial"] is True
    assert len(frozen["lines"]) == 3
    with pytest.raises(DomainError) as again:
        carbon_ledger.close_ledger_month(store, ACTOR, "LED26-03B", "NORTH", "2026-03")
    assert again.value.code == "conflict"
    carbon_factors.create_factor(store, ACTOR, "GRID26", "electricity", 0.5, "2026-01-01")
    restated = carbon_ledger.restate_ledger_month(
        store, ACTOR, "LED26-03R", "LED26-03", "grid factor pinned for 2026"
    )
    assert restated["total_kg"] == 10268.0
    assert restated["restates_code"] == "LED26-03"
    assert carbon_ledger.get_ledger_month(store, "LED26-03")["status"] == "superseded"
    assert [m["code"] for m in carbon_ledger.list_ledger_months(store, "NORTH", "frozen")] == [
        "LED26-03R"
    ]
    with pytest.raises(DomainError):
        carbon_ledger.close_ledger_month(store, ACTOR, "BAD", "NORTH", "2026-13")
    trend = carbon_reports.ledger_trend(store, "NORTH")
    assert [m["month"] for m in trend["months"]] == ["2026-03"]
    assert trend["partial"] is True
    summary = carbon_reports.accounting_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["frozen_months"] == 1
    assert summary["frozen_kg"] == 10268.0


def test_budget_variance_compare_and_watchlist(store: Store, seeded: None) -> None:
    carbon_planning.create_budget(store, ACTOR, "BUD26", "NORTH", 2026, 20000.0)
    carbon_planning.set_budget_status(store, ACTOR, "BUD26", "active")
    variance = carbon_reports.budget_variance(store, "NORTH", 2026, as_of="2026-03-02")
    assert variance["actual_kg"] == 8668.0
    assert variance["elapsed_days"] == 61
    assert variance["pro_rata_kg"] == round(20000.0 * 61 / 365, 3)
    assert variance["projected_year_kg"] == round(8668.0 * 365 / 61, 3)
    assert variance["on_track"] is False
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    comparison = carbon_reports.compare_budgets(store, 2026, as_of="2026-03-02")
    assert comparison["plants"][0]["plant_code"] == "NORTH"
    assert comparison["plants"][0]["rank"] == 1
    assert comparison["plants"][1]["budget_kg"] is None
    assert comparison["partial"] is True
    with pytest.raises(DomainError) as no_budget:
        carbon_reports.budget_variance(store, "SOUTH", 2026, as_of="2026-03-02")
    assert no_budget.value.code == "not_found"
    carbon_factors.create_factor(store, ACTOR, "DSL20", "diesel", 2.7, "2020-01-01")
    watch = carbon_reports.watchlist(store, as_of="2026-06-01")
    assert [row["plant_code"] for row in watch["over_trajectory"]] == ["NORTH"]
    assert [row["code"] for row in watch["stale_factors"]] == ["DSL20"]
    assert {row["meter_code"] for row in watch["silent_meters"]} == {"ELEC1", "DSL1", "SOL1"}
    assert watch["problems"] == 5


def test_factor_coverage_and_csv_datasets(store: Store, seeded: None, tmp_path: Path) -> None:
    energy.create_meter(store, ACTOR, "GAS1", "NORTH", "Boiler gas", "natural_gas")
    coverage = carbon_reports.factor_coverage(store, "NORTH", "2026-03-01", "2026-03-31")
    assert coverage["silent_meters"] == ["GAS1"]
    assert coverage["registry_lines"] == 0
    assert coverage["partial"] is True
    carbon_ledger.close_ledger_month(store, ACTOR, "LED26-03", "NORTH", "2026-03")
    target = tmp_path / "ledger.csv"
    result = csv_export.export_csv(store, "carbon_ledger", target, plant_code="NORTH")
    assert result["rows"] == 1
    assert "LED26-03,2026-03-01,frozen,8668.0" in target.read_text(encoding="utf-8")
    lines = csv_export.export_csv(store, "carbon_ledger_lines", tmp_path / "lines.csv")
    assert lines["rows"] == 3
