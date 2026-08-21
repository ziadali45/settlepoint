"""Argument definitions for carbon accounting commands."""

from __future__ import annotations

from typing import Any

from settlepoint import carbon_factors, carbon_ledger_months, carbon_planning, carbon_projects
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE_REQUIRED,
    UNTIL_REQUIRED,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

_FACTOR_AND_BUDGET = (
    Command(
        "factor-add",
        "carbon_acct_factor_add",
        "register an emission factor",
        CODE,
        Arg("--source-kind", carbon_factors.SOURCE_KINDS, True),
        Arg("--factor", float, True, help_text="kg CO2e per unit"),
        Arg("--effective-from", True),
        "--chemical",
        "--effective-until",
        "--supersedes",
        Arg("--source-note", ""),
    ),
    Command(
        "factor-list",
        "carbon_acct_factor_list",
        "list emission factors",
        Arg("--source-kind", carbon_factors.SOURCE_KINDS),
        Arg("--status", carbon_factors.FACTOR_STATUSES),
        "--chemical",
    ),
    Command("factor-show", "carbon_acct_factor_show", "show an emission factor", CODE),
    Command(
        "factor-retire",
        "carbon_acct_factor_retire",
        "retire a factor",
        CODE,
        Arg("--effective-until", True),
    ),
    Command(
        "factor-effective",
        "carbon_acct_factor_effective",
        "factor in force on a date",
        Arg("--source-kind", carbon_factors.SOURCE_KINDS, True),
        Arg("--on-date", True),
        "--chemical",
    ),
    Command(
        "budget-add",
        "carbon_acct_budget_add",
        "open an annual carbon budget",
        CODE,
        PLANT_REQUIRED,
        Arg("--year", int, True),
        Arg("--budget-kg", float, True),
        Arg("--baseline-kg", float),
    ),
    Command(
        "budget-list",
        "carbon_acct_budget_list",
        "list carbon budgets",
        PLANT,
        Arg("--status", carbon_planning.BUDGET_STATUSES),
        Arg("--year", int),
    ),
    Command("budget-show", "carbon_acct_budget_show", "show a carbon budget", CODE),
    Command(
        "budget-status",
        "carbon_acct_budget_status",
        "change budget status",
        CODE,
        Arg("status", carbon_planning.BUDGET_STATUSES),
    ),
    Command(
        "budget-variance",
        "carbon_acct_budget_variance",
        "actuals versus budget",
        PLANT_REQUIRED,
        Arg("--year", int, True),
        AS_OF,
    ),
)

_PROJECT_AND_SAVING = (
    Command(
        "project-add",
        "carbon_acct_project_add",
        "register abatement project",
        CODE,
        PLANT_REQUIRED,
        Arg("--name", True),
        Arg("--category", carbon_projects.PROJECT_CATEGORIES, True),
        Arg("--expected-kg-per-year", float, True),
        Arg("--capex", "0"),
        Arg("--expected-saving-per-year", "0"),
        "--starts-on",
    ),
    Command(
        "project-list",
        "carbon_acct_project_list",
        "list abatement projects",
        PLANT,
        Arg("--status", carbon_projects.PROJECT_STATUSES),
        Arg("--category", carbon_projects.PROJECT_CATEGORIES),
    ),
    Command("project-show", "carbon_acct_project_show", "show an abatement project", CODE),
    Command(
        "project-status",
        "carbon_acct_project_status",
        "change project status",
        CODE,
        Arg("status", carbon_projects.PROJECT_STATUSES),
        "--completed-on",
    ),
    Command(
        "saving-record",
        "carbon_acct_saving_record",
        "record realised saving",
        CODE,
        Arg("--project", True),
        Arg("--month", True, help_text="YYYY-MM"),
        Arg("--realised-kg", float, True),
        Arg("--saving-amount", "0"),
        Arg("--note", ""),
    ),
    Command(
        "saving-list", "carbon_acct_saving_list", "list realised savings", Arg("--project", True)
    ),
)

_LEDGER_AND_REPORTS = (
    Command(
        "ledger-close",
        "carbon_acct_ledger_close",
        "freeze a ledger month",
        CODE,
        PLANT_REQUIRED,
        Arg("--month", True, help_text="YYYY-MM"),
    ),
    Command(
        "ledger-list",
        "carbon_acct_ledger_list",
        "list ledger months",
        PLANT,
        Arg("--status", carbon_ledger_months.LEDGER_STATUSES),
    ),
    Command("ledger-show", "carbon_acct_ledger_show", "show a frozen ledger month", CODE),
    Command(
        "ledger-restate",
        "carbon_acct_ledger_restate",
        "restate a month",
        CODE,
        Arg("--restates", True),
        Arg("--reason", True),
    ),
    Command(
        "scope-report",
        "carbon_acct_scope_report",
        "scope-split emissions",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "summary",
        "carbon_acct_summary",
        "accounting summary",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command("trend", "carbon_acct_trend", "frozen monthly trend", PLANT_REQUIRED),
    Command(
        "compare",
        "carbon_acct_compare",
        "rank plants against budgets",
        Arg("--year", int, True),
        AS_OF,
    ),
    Command(
        "watchlist", "carbon_acct_watchlist", "over-trajectory and stale-factor watchlist", AS_OF
    ),
    Command(
        "coverage",
        "carbon_acct_coverage",
        "meter and factor coverage",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)

_CARBON_LEDGER = CommandGroup(
    "carbon-ledger",
    "carbon accounting: factors, budgets, abatement, ledger",
    *_FACTOR_AND_BUDGET,
    *_PROJECT_AND_SAVING,
    *_LEDGER_AND_REPORTS,
)


def register_carbon_accounting(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _CARBON_LEDGER)
