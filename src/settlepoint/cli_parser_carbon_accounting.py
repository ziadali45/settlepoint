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


def _plant_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> None:
    cmd = leaf(g, name, handler, help_text)
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _project_leaves(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "project-add", "carbon_acct_project_add", "register abatement project")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--category", required=True, choices=carbon_planning.PROJECT_CATEGORIES)
    cmd.add_argument("--expected-kg-per-year", type=float, required=True)
    cmd.add_argument("--capex", default="0")
    cmd.add_argument("--expected-saving-per-year", default="0")
    cmd.add_argument("--starts-on")
    cmd = leaf(g, "project-list", "carbon_acct_project_list", "list abatement projects")
    plant_arg(cmd)
    status_filter(cmd, carbon_planning.PROJECT_STATUSES)
    cmd.add_argument("--category", choices=carbon_planning.PROJECT_CATEGORIES)
    code_leaf(leaf, g, "project-show", "carbon_acct_project_show", "show an abatement project")
    cmd = code_leaf(
        leaf, g, "project-status", "carbon_acct_project_status", "change project status"
    )
    cmd.add_argument("status", choices=carbon_planning.PROJECT_STATUSES)
    cmd.add_argument("--completed-on")
    cmd = code_leaf(leaf, g, "saving-record", "carbon_acct_saving_record", "record realised saving")
    cmd.add_argument("--project", required=True)
    cmd.add_argument("--month", required=True, help="YYYY-MM")
    cmd.add_argument("--realised-kg", type=float, required=True)
    cmd.add_argument("--saving-amount", default="0")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "saving-list", "carbon_acct_saving_list", "list realised savings")
    cmd.add_argument("--project", required=True)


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
    for command in _FACTOR_AND_BUDGET:
        register_leaf(leaf, g, command)
    _project_leaves(leaf, g)
    _ledger_leaves(leaf, g)
    _report_leaves(leaf, g)
