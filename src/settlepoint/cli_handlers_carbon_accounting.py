"""Handlers for carbon accounting commands.

Negative answers exit 1: a factor figure resting on a default or
missing basis, a budget projected to be missed, a saving month
below expectation, a frozen month that is partial, and any report
flagged partial.
"""

from __future__ import annotations

from settlepoint import (
    carbon_factors,
    carbon_ledger,
    carbon_ledger_months,
    carbon_planning,
    carbon_projects,
    carbon_reports,
)
from settlepoint.cli_support import Handler, call, call_negative

CARBON_ACCOUNTING_HANDLERS: dict[str, Handler] = {
    "carbon_acct_factor_add": call(
        carbon_factors.create_factor,
        "actor",
        "code",
        factor_source_kind="source_kind",
        factor_kg_per_unit="factor",
        factor_effective_from="effective_from",
        factor_chemical="chemical",
        factor_effective_until="effective_until",
        factor_supersedes="supersedes",
        factor_source_note="source_note",
    ),
    "carbon_acct_factor_list": call(
        carbon_factors.list_factors, "source_kind", "status", chemical_code="chemical"
    ),
    "carbon_acct_factor_show": call(carbon_factors.get_factor, "code"),
    "carbon_acct_factor_retire": call(
        carbon_factors.retire_factor, "actor", "code", retire_until="effective_until"
    ),
    "carbon_acct_factor_effective": call_negative(
        carbon_factors.effective_factor,
        "partial",
        "source_kind",
        "on_date",
        chemical_code="chemical",
    ),
    "carbon_acct_budget_add": call(
        carbon_planning.create_budget,
        "actor",
        "code",
        "plant",
        budget_year="year",
        budget_kg="budget_kg",
        budget_baseline_kg="baseline_kg",
    ),
    "carbon_acct_budget_list": call(
        carbon_planning.list_budgets, "plant", "status", budget_year="year"
    ),
    "carbon_acct_budget_show": call(carbon_planning.get_budget, "code"),
    "carbon_acct_budget_status": call_negative(
        carbon_planning.set_budget_status,
        lambda r: r["status"] == "closed",
        "actor",
        "code",
        "status",
    ),
    "carbon_acct_budget_variance": call_negative(
        carbon_reports.budget_variance,
        lambda r: r["partial"] or r["on_track"] is False,
        "plant",
        budget_year="year",
        as_of="as_of",
    ),
    "carbon_acct_project_add": call(
        carbon_projects.create_project,
        "actor",
        "code",
        "plant",
        "name",
        project_category="category",
        project_expected_kg_per_year="expected_kg_per_year",
        project_capex="capex",
        project_expected_saving_per_year="expected_saving_per_year",
        project_starts_on="starts_on",
    ),
    "carbon_acct_project_list": call(carbon_projects.list_projects, "plant", "status", "category"),
    "carbon_acct_project_show": call(carbon_projects.get_project, "code"),
    "carbon_acct_project_status": call_negative(
        carbon_projects.set_project_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
        project_completed_on="completed_on",
    ),
    "carbon_acct_saving_record": call_negative(
        carbon_planning.record_saving,
        lambda r: float(r["realised_vs_expected_pct"]) < 100.0,
        "actor",
        "code",
        "project",
        saving_month="month",
        saving_realised_kg="realised_kg",
        saving_amount="saving_amount",
        saving_note="note",
    ),
    "carbon_acct_saving_list": call(carbon_planning.list_savings, "project"),
}


CARBON_ACCOUNTING_HANDLERS.update(
    {
        "carbon_acct_ledger_close": call_negative(
            carbon_ledger_months.close_ledger_month,
            "partial",
            "actor",
            "code",
            "plant",
            ledger_month="month",
        ),
        "carbon_acct_ledger_list": call(carbon_ledger_months.list_ledger_months, "plant", "status"),
        "carbon_acct_ledger_show": call_negative(
            carbon_ledger_months.get_ledger_month, "partial", "code"
        ),
        "carbon_acct_ledger_restate": call_negative(
            carbon_ledger_months.restate_ledger_month,
            "partial",
            "actor",
            "code",
            restates_code="restates",
            restatement_reason="reason",
        ),
        "carbon_acct_scope_report": call_negative(
            carbon_ledger.scope_report, "partial", "plant", "since", "until"
        ),
        "carbon_acct_summary": call_negative(
            carbon_reports.accounting_summary, "partial", "plant", "since", "until"
        ),
        "carbon_acct_trend": call_negative(carbon_reports.ledger_trend, "partial", "plant"),
        "carbon_acct_compare": call_negative(
            carbon_reports.compare_budgets, "partial", budget_year="year", as_of="as_of"
        ),
        "carbon_acct_watchlist": call_negative(
            carbon_reports.watchlist, lambda r: int(r["problems"]) > 0, as_of="as_of"
        ),
        "carbon_acct_coverage": call_negative(
            carbon_reports.factor_coverage, "partial", "plant", "since", "until"
        ),
    }
)
