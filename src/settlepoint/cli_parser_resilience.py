"""Argument definitions for asset resilience and sewer CCTV commands."""

from __future__ import annotations

from typing import Any

from settlepoint import cctv, resilience, resilience_options, resilience_plans
from settlepoint.cli_parser_ops import (
    Group,
    Leaf,
    code_leaf,
    plant_arg,
    report_leaves,
    status_arg,
    status_filter,
)


def _period_args(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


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
    cmd.add_argument("--kind", required=True, choices=resilience_options.OPTION_KINDS)
    cmd.add_argument("--cost", required=True)
    cmd.add_argument("--risk-reduction-pct", type=float, required=True)
    cmd = leaf(g, "option-list", "resilience_option_list", "list adaptation options")
    plant_arg(cmd)
    cmd.add_argument("--assessment")
    status_filter(cmd, resilience_options.OPTION_STATUSES)
    cmd.add_argument("--kind", choices=resilience_options.OPTION_KINDS)
    cmd = code_leaf(leaf, g, "option-status", "resilience_option_status", "change option status")
    status_arg(cmd, resilience_options.OPTION_STATUSES)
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
    report_leaves(
        leaf,
        g,
        "resilience",
        "residual risk and adaptation summary",
        "rank plants by residual risk",
    )


def register_cctv(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("cctv", "sewer CCTV surveys and coded defect observations")
    leaf(g, "codes", "cctv_codes", "list the internal defect code table")
    cmd = code_leaf(leaf, g, "survey-add", "cctv_survey_add", "record a CCTV survey")
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--surveyed-on", required=True)
    cmd.add_argument("--surveyed-length-m", type=float, required=True)
    cmd.add_argument("--direction", choices=cctv.DIRECTIONS, default="downstream")
    cmd.add_argument("--crew", default="")
    cmd.add_argument("--status", choices=cctv.SURVEY_STATUSES, default="complete")
    cmd = leaf(g, "survey-list", "cctv_survey_list", "list CCTV surveys")
    cmd.add_argument("--pipe")
    plant_arg(cmd)
    status_filter(cmd, cctv.SURVEY_STATUSES)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    code_leaf(leaf, g, "survey-show", "cctv_survey_show", "show a CCTV survey")
    cmd = code_leaf(leaf, g, "defect-add", "cctv_defect_add", "record a coded defect")
    cmd.add_argument("--survey", required=True)
    cmd.add_argument("--defect-code", required=True)
    cmd.add_argument("--chainage-m", type=float, required=True)
    cmd.add_argument("--clock-position", type=int)
    cmd.add_argument("--extent-pct", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "defects", "cctv_defects", "list defect observations")
    cmd.add_argument("--survey")
    cmd.add_argument("--pipe")
    cmd.add_argument("--category", choices=cctv.CATEGORIES)
    cmd.add_argument("--min-severity", type=int)
    cmd = leaf(g, "grade", "cctv_grade", "segment condition grade from latest survey")
    cmd.add_argument("--pipe", required=True)
    cmd = leaf(g, "coverage", "cctv_coverage", "surveyed share of sewer length")
    plant_arg(cmd, required=True)
    _period_args(cmd)
    report_leaves(leaf, g, "cctv", "survey grades and defect summary", "rank plants by coverage")
