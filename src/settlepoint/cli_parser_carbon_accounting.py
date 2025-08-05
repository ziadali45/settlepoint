"""Argument definitions for carbon accounting commands."""

from __future__ import annotations

from typing import Any

from settlepoint import carbon_factors, carbon_ledger, carbon_planning
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _plant_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> None:
    cmd = leaf(g, name, handler, help_text)
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _factor_leaves(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "factor-add", "carbon_acct_factor_add", "register an emission factor")
    cmd.add_argument("--source-kind", required=True, choices=carbon_factors.SOURCE_KINDS)
    cmd.add_argument("--factor", type=float, required=True, help="kg CO2e per unit")
    cmd.add_argument("--effective-from", required=True)
    cmd.add_argument("--chemical")
    cmd.add_argument("--effective-until")
    cmd.add_argument("--supersedes")
    cmd.add_argument("--source-note", default="")
    cmd = leaf(g, "factor-list", "carbon_acct_factor_list", "list emission factors")
    cmd.add_argument("--source-kind", choices=carbon_factors.SOURCE_KINDS)
    status_filter(cmd, carbon_factors.FACTOR_STATUSES)
    cmd.add_argument("--chemical")
    code_leaf(leaf, g, "factor-show", "carbon_acct_factor_show", "show an emission factor")
    cmd = code_leaf(leaf, g, "factor-retire", "carbon_acct_factor_retire", "retire a factor")
    cmd.add_argument("--effective-until", required=True)
    cmd = leaf(g, "factor-effective", "carbon_acct_factor_effective", "factor in force on a date")
    cmd.add_argument("--source-kind", required=True, choices=carbon_factors.SOURCE_KINDS)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--chemical")


def _budget_leaves(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "budget-add", "carbon_acct_budget_add", "open an annual carbon budget")
    plant_arg(cmd, required=True)
    cmd.add_argument("--year", type=int, required=True)
    cmd.add_argument("--budget-kg", type=float, required=True)
    cmd.add_argument("--baseline-kg", type=float)
    cmd = leaf(g, "budget-list", "carbon_acct_budget_list", "list carbon budgets")
    plant_arg(cmd)
    status_filter(cmd, carbon_planning.BUDGET_STATUSES)
    cmd.add_argument("--year", type=int)
    code_leaf(leaf, g, "budget-show", "carbon_acct_budget_show", "show a carbon budget")
    cmd = code_leaf(leaf, g, "budget-status", "carbon_acct_budget_status", "change budget status")
    cmd.add_argument("status", choices=carbon_planning.BUDGET_STATUSES)
    cmd = leaf(g, "budget-variance", "carbon_acct_budget_variance", "actuals versus budget")
    plant_arg(cmd, required=True)
    cmd.add_argument("--year", type=int, required=True)
    cmd.add_argument("--as-of")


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
