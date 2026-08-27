"""Argument definitions for lab capacity and analytical methods."""

from __future__ import annotations

from typing import Any

from settlepoint import (
    lab_analysts,
    lab_capacity,
    lab_method_studies,
    lab_methods,
    lab_uncertainty,
    specs,
)
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _period(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _plant_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> Any:
    cmd = leaf(g, name, handler, help_text)
    plant_arg(cmd, required=True)
    _period(cmd)
    return cmd


def _reports(leaf: Leaf, g: Any, prefix: str, summary_help: str, compare_help: str) -> None:
    _plant_period(leaf, g, "summary", f"{prefix}_summary", summary_help)
    cmd = leaf(g, "trend", f"{prefix}_trend", "monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{prefix}_compare", compare_help)
    _period(cmd)


def register_lab_capacity(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("lab-capacity", "laboratory capacity planning")
    cmd = code_leaf(leaf, g, "resource-add", "lab_capacity_resource_add", "register a resource")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=lab_capacity.RESOURCE_KINDS)
    cmd.add_argument("--method-group", required=True, choices=lab_capacity.METHOD_GROUPS)
    cmd.add_argument("--daily-capacity", type=int, required=True)
    cmd = leaf(g, "resource-list", "lab_capacity_resource_list", "list resources")
    plant_arg(cmd)
    cmd.add_argument("--method-group", choices=lab_capacity.METHOD_GROUPS)
    status_filter(cmd, lab_capacity.RESOURCE_STATUSES)
    code_leaf(leaf, g, "resource-show", "lab_capacity_resource_show", "show a resource")
    cmd = code_leaf(
        leaf, g, "resource-status", "lab_capacity_resource_status", "change resource status"
    )
    cmd.add_argument("status", choices=lab_capacity.RESOURCE_STATUSES)
    cmd = code_leaf(leaf, g, "analyst-add", "lab_capacity_analyst_add", "register an analyst")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--daily-capacity", type=int, required=True)
    cmd.add_argument("--overtime-per-hour", default="0")
    cmd = leaf(g, "analyst-list", "lab_capacity_analyst_list", "list analysts")
    plant_arg(cmd)
    status_filter(cmd, lab_analysts.ANALYST_STATUSES)
    cmd = leaf(g, "analyst-skill", "lab_capacity_analyst_skill", "certify an analyst skill")
    cmd.add_argument("--analyst", required=True)
    cmd.add_argument("--method-group", required=True, choices=lab_capacity.METHOD_GROUPS)
    cmd.add_argument("--proficiency", type=int, required=True)
    cmd.add_argument("--certified-on", required=True)
    cmd.add_argument("--expires-on")
    cmd = code_leaf(leaf, g, "shift-add", "lab_capacity_shift_add", "roster an analyst shift")
    cmd.add_argument("--analyst", required=True)
    cmd.add_argument("--shift-date", required=True)
    cmd.add_argument("--shift-name", required=True, choices=lab_analysts.SHIFT_NAMES)
    cmd.add_argument("--hours", type=float, required=True)
    cmd.add_argument("--status", choices=lab_analysts.SHIFT_STATUSES, default="rostered")
    cmd = code_leaf(leaf, g, "day-record", "lab_capacity_day_record", "record a capacity day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--method-group", required=True, choices=lab_capacity.METHOD_GROUPS)
    cmd.add_argument("--day", required=True)
    cmd.add_argument("--demand-samples", type=int, required=True)
    cmd.add_argument("--completed-samples", type=int, required=True)
    cmd.add_argument("--backlog-samples", type=int, required=True)
    cmd.add_argument("--overtime-cost", default="0")
    cmd.add_argument("--outsourced-samples", type=int, default=0)
    cmd.add_argument("--outsource-cost", default="0")
    _plant_period(leaf, g, "forecast", "lab_capacity_forecast", "scheduled demand forecast")
    _plant_period(leaf, g, "utilisation", "lab_capacity_utilisation", "recorded utilisation")
    cmd = leaf(g, "backlog", "lab_capacity_backlog", "open job backlog ageing")
    plant_arg(cmd, required=True)
    cmd.add_argument("--as-of")
    cmd = _plant_period(
        leaf, g, "cost-compare", "lab_capacity_cost_compare", "overtime versus outsourcing"
    )
    cmd.add_argument("--overtime-per-sample", required=True)
    cmd.add_argument("--outsource-per-sample", required=True)
    cmd.add_argument("--overtime-samples-per-hour", type=float, default=5.0)
    cmd = _plant_period(leaf, g, "what-if", "lab_capacity_what_if", "extra capacity what-if")
    cmd.add_argument("--method-group", required=True, choices=lab_capacity.METHOD_GROUPS)
    cmd.add_argument("--add-resource-capacity", type=int, default=0)
    cmd.add_argument("--add-analyst-capacity", type=int, default=0)
    cmd.add_argument("--outsource-per-sample", default="0")
    _reports(leaf, g, "lab_capacity", "throughput and relief cost", "rank plants by completion")


def register_lab_method(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("lab-method", "analytical method validation and uncertainty")
    cmd = code_leaf(leaf, g, "method-add", "lab_method_add", "register an analytical method")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--technique", required=True)
    cmd.add_argument("--reporting-limit", type=float, required=True)
    cmd.add_argument("--qc-target", type=float, required=True)
    cmd.add_argument("--qc-sd", type=float, required=True)
    cmd.add_argument("--version-label", default="1")
    cmd.add_argument("--review-interval-days", type=int, default=365)
    cmd.add_argument("--last-reviewed-on")
    cmd = leaf(g, "method-list", "lab_method_list", "list analytical methods")
    plant_arg(cmd)
    status_filter(cmd, lab_methods.METHOD_STATUSES)
    cmd.add_argument("--parameter", choices=specs.PARAMETERS)
    code_leaf(leaf, g, "method-show", "lab_method_show", "show an analytical method")
    cmd = code_leaf(leaf, g, "method-status", "lab_method_status", "change method status")
    cmd.add_argument("status", choices=lab_methods.METHOD_STATUSES)
    cmd = code_leaf(leaf, g, "method-review", "lab_method_review", "record a method review")
    cmd.add_argument("--reviewed-on", required=True)
    cmd = code_leaf(leaf, g, "study-add", "lab_method_study_add", "record a validation study")
    cmd.add_argument("--method", required=True)
    cmd.add_argument("--studied-on", required=True)
    cmd.add_argument("--kind", required=True, choices=lab_method_studies.STUDY_KINDS)
    cmd.add_argument("--replicates", type=int, default=1)
    cmd.add_argument("--analyst", default="")
    for flag in (
        "--slope",
        "--intercept",
        "--r-squared",
        "--lod",
        "--loq",
        "--recovery-pct",
        "--rsd-pct",
    ):
        cmd.add_argument(flag, type=float)
    cmd = code_leaf(leaf, g, "budget-add", "lab_method_budget_add", "open an uncertainty budget")
    cmd.add_argument("--method", required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--measurand-value", type=float, required=True)
    cmd.add_argument("--coverage-factor", type=float, default=2.0)
    cmd = leaf(g, "component-add", "lab_method_component_add", "add an uncertainty component")
    cmd.add_argument("--budget", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--distribution", required=True, choices=lab_uncertainty.DISTRIBUTIONS)
    cmd.add_argument("--input-value", type=float, required=True)
    cmd.add_argument("--sensitivity", type=float, default=1.0)
    code_leaf(leaf, g, "budget-show", "lab_method_budget_show", "show an uncertainty budget")
    cmd = code_leaf(leaf, g, "qc-add", "lab_method_qc_add", "record a QC result")
    cmd.add_argument("--method", required=True)
    cmd.add_argument("--measured-on", required=True)
    cmd.add_argument("--measured-value", type=float, required=True)
    cmd.add_argument("--analyst", default="")
    cmd = leaf(g, "qc-chart", "lab_method_qc_chart", "QC control chart")
    cmd.add_argument("--method", required=True)
    cmd = leaf(g, "review-due", "lab_method_review_due", "methods due for review")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd.add_argument("--within-days", type=int, default=30)
    _reports(leaf, g, "lab_method", "validation and QC health", "rank plants by validation")
