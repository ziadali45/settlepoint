"""Argument definitions for carbon accounting commands."""

from __future__ import annotations

from typing import Any

from settlepoint import carbon_factors, carbon_ledger, carbon_planning
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    Arg,
    Command,
    register_leaf,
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
        Arg("--category", carbon_planning.PROJECT_CATEGORIES, True),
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
        Arg("--status", carbon_planning.PROJECT_STATUSES),
        Arg("--category", carbon_planning.PROJECT_CATEGORIES),
    ),
    Command("project-show", "carbon_acct_project_show", "show an abatement project", CODE),
    Command(
        "project-status",
        "carbon_acct_project_status",
        "change project status",
        CODE,
        Arg("status", carbon_planning.PROJECT_STATUSES),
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


def _plant_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> None:
    cmd = leaf(g, name, handler, help_text)
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _ledger_leaves(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "ledger-close", "carbon_acct_ledger_close", "freeze a ledger month")
    plant_arg(cmd, required=True)
    cmd.add_argument("--month", required=True, help="YYYY-MM")
    cmd = leaf(g, "ledger-list", "carbon_acct_ledger_list", "list ledger months")
    plant_arg(cmd)
    status_filter(cmd, carbon_ledger.LEDGER_STATUSES)
    code_leaf(leaf, g, "ledger-show", "carbon_acct_ledger_show", "show a frozen ledger month")
    cmd = code_leaf(leaf, g, "ledger-restate", "carbon_acct_ledger_restate", "restate a month")
    cmd.add_argument("--restates", required=True)
    cmd.add_argument("--reason", required=True)


def _report_leaves(leaf: Leaf, g: Any) -> None:
    _plant_period(leaf, g, "scope-report", "carbon_acct_scope_report", "scope-split emissions")
    _plant_period(leaf, g, "summary", "carbon_acct_summary", "accounting summary")
    cmd = leaf(g, "trend", "carbon_acct_trend", "frozen monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", "carbon_acct_compare", "rank plants against budgets")
    cmd.add_argument("--year", type=int, required=True)
    cmd.add_argument("--as-of")
    cmd = leaf(
        g, "watchlist", "carbon_acct_watchlist", "over-trajectory and stale-factor watchlist"
    )
    cmd.add_argument("--as-of")
    _plant_period(leaf, g, "coverage", "carbon_acct_coverage", "meter and factor coverage")


def register_carbon_accounting(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("carbon-ledger", "carbon accounting: factors, budgets, abatement, ledger")
    for command in _FACTOR_AND_BUDGET + _PROJECT_AND_SAVING:
        register_leaf(leaf, g, command)
    _ledger_leaves(leaf, g)
    _report_leaves(leaf, g)
