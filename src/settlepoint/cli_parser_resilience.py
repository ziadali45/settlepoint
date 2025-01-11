"""Argument definitions for asset resilience and sewer CCTV commands."""

from __future__ import annotations

from typing import Any

from settlepoint import resilience, resilience_plans
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def _period_args(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _report_leaves(leaf: Leaf, g: Any, prefix: str, summary_help: str, compare_help: str) -> None:
    cmd = leaf(g, "summary", f"{prefix}_summary", summary_help)
    plant_arg(cmd, required=True)
    _period_args(cmd)
    cmd = leaf(g, "trend", f"{prefix}_trend", "monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{prefix}_compare", compare_help)
    _period_args(cmd)


def register_resilience(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("resilience", "asset criticality, climate exposure and adaptation")
    cmd = code_leaf(leaf, g, "assess-add", "resilience_assess_add", "score criticality risk")
    plant_arg(cmd, required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--consequence", type=int, required=True)
    cmd.add_argument("--likelihood", type=int, required=True)
    cmd.add_argument("--asset")
    cmd.add_argument("--basis", default="")
    cmd = leaf(g, "assess-list", "resilience_assess_list", "list risk assessments")
    plant_arg(cmd)
    cmd.add_argument("--asset")
    status_filter(cmd, resilience.ASSESSMENT_STATUSES)
    cmd.add_argument("--band", choices=resilience.RISK_BANDS)
    cmd = code_leaf(leaf, g, "exposure-set", "resilience_exposure_set", "set hazard exposure")
    plant_arg(cmd, required=True)
    cmd.add_argument("--hazard", required=True, choices=resilience.HAZARDS)
    cmd.add_argument("--scenario", required=True, choices=resilience.SCENARIOS)
    cmd.add_argument("--level", type=int, required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--asset")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "exposures", "resilience_exposures", "list hazard exposures")
    plant_arg(cmd)
    cmd.add_argument("--hazard", choices=resilience.HAZARDS)
    cmd.add_argument("--scenario", choices=resilience.SCENARIOS)
    cmd.add_argument("--min-level", type=int)
    cmd = code_leaf(leaf, g, "option-add", "resilience_option_add", "propose an adaptation option")
    cmd.add_argument("--assessment", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=resilience.OPTION_KINDS)
    cmd.add_argument("--cost", required=True)
    cmd.add_argument("--risk-reduction-pct", type=float, required=True)
    cmd = leaf(g, "option-list", "resilience_option_list", "list adaptation options")
    plant_arg(cmd)
    cmd.add_argument("--assessment")
    status_filter(cmd, resilience.OPTION_STATUSES)
    cmd.add_argument("--kind", choices=resilience.OPTION_KINDS)
    cmd = code_leaf(leaf, g, "option-status", "resilience_option_status", "change option status")
    status_arg(cmd, resilience.OPTION_STATUSES)
    cmd.add_argument("--implemented-on")
    cmd = code_leaf(leaf, g, "plan-add", "resilience_plan_add", "open a resilience plan")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--horizon-year", type=int, required=True)
    cmd.add_argument("--budget", default="0")
    cmd = leaf(g, "plan-list", "resilience_plan_list", "list resilience plans")
    plant_arg(cmd)
    status_filter(cmd, resilience_plans.PLAN_STATUSES)
    code_leaf(leaf, g, "plan-show", "resilience_plan_show", "show a resilience plan")
    cmd = code_leaf(leaf, g, "plan-status", "resilience_plan_status", "change plan status")
    status_arg(cmd, resilience_plans.PLAN_STATUSES)
    cmd = code_leaf(leaf, g, "action-add", "resilience_action_add", "add a plan action")
    cmd.add_argument("--plan", required=True)
    cmd.add_argument("--title", required=True)
    cmd.add_argument("--priority", type=int, required=True)
    cmd.add_argument("--due-on", required=True)
    cmd.add_argument("--option")
    cmd.add_argument("--owner", default="")
    cmd.add_argument("--cost")
    cmd = leaf(g, "action-list", "resilience_action_list", "list plan actions")
    cmd.add_argument("--plan")
    status_filter(cmd, resilience_plans.ACTION_STATUSES)
    cmd.add_argument("--as-of")
    cmd.add_argument("--overdue-only", action="store_true")
    cmd = code_leaf(leaf, g, "action-status", "resilience_action_status", "change action status")
    status_arg(cmd, resilience_plans.ACTION_STATUSES)
    cmd.add_argument("--completed-on")
    _report_leaves(
        leaf,
        g,
        "resilience",
        "residual risk and adaptation summary",
        "rank plants by residual risk",
    )
