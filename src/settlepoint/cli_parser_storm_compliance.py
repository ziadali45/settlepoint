"""Argument definitions for storm overflow compliance returns."""

from __future__ import annotations

from typing import Any

from settlepoint import storm_compliance, storm_compliance_workflow, storm_investigations
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _period(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _plant_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> Any:
    cmd = leaf(g, name, handler, help_text)
    plant_arg(cmd, required=True)
    _period(cmd)
    return cmd


def register_storm_compliance(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("storm-compliance", "storm overflow compliance returns")
    cmd = code_leaf(leaf, g, "target-add", "storm_target_add", "state a catchment target")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--effective-from", required=True)
    cmd.add_argument("--effective-to")
    cmd.add_argument("--max-spills", type=int, required=True)
    cmd.add_argument("--max-duration-hours", type=float, required=True)
    cmd.add_argument("--max-dry-spills", type=int, default=0)
    cmd = leaf(g, "target-list", "storm_target_list", "list catchment targets")
    cmd.add_argument("--catchment")
    plant_arg(cmd)
    code_leaf(leaf, g, "target-show", "storm_target_show", "show a catchment target")
    cmd = leaf(g, "monitor-record", "storm_monitor_record", "record a monitor day")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--read-on", required=True)
    cmd.add_argument("--rainfall-mm", type=float, required=True)
    cmd.add_argument("--uptime-pct", type=float, required=True)
    cmd.add_argument("--gauge-status", choices=storm_compliance.GAUGE_STATUSES, default="ok")
    cmd = leaf(g, "monitor-list", "storm_monitor_list", "list monitor days")
    cmd.add_argument("--catchment")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "period-add", "storm_period_add", "open a return period")
    plant_arg(cmd, required=True)
    cmd.add_argument("--kind", required=True, choices=storm_compliance.PERIOD_KINDS)
    cmd.add_argument("--period-start", required=True)
    cmd.add_argument("--period-end", required=True)
    cmd.add_argument("--due-on", required=True)
    cmd.add_argument("--note", default="")
    cmd.add_argument("--supersedes")
    cmd = leaf(g, "period-list", "storm_period_list", "list return periods")
    plant_arg(cmd)
    status_filter(cmd, storm_compliance.PERIOD_STATUSES)
    cmd.add_argument("--kind", choices=storm_compliance.PERIOD_KINDS)
    code_leaf(leaf, g, "period-show", "storm_period_show", "show a return period")
    code_leaf(leaf, g, "period-freeze", "storm_period_freeze", "freeze return snapshots")
    cmd = code_leaf(leaf, g, "check-set", "storm_check_set", "record a preparation check")
    cmd.add_argument("--check", required=True, choices=storm_compliance_workflow.CHECK_KEYS)
    cmd.add_argument("--status", required=True, choices=storm_compliance_workflow.CHECK_STATUSES)
    cmd.add_argument("--checked-on")
    cmd.add_argument("--note", default="")
    cmd = code_leaf(leaf, g, "period-sign-off", "storm_period_sign_off", "sign off a return")
    cmd.add_argument("--signed-off-on")
    cmd = code_leaf(leaf, g, "period-submit", "storm_period_submit", "submit a return")
    cmd.add_argument("--submitted-on")
    cmd = code_leaf(leaf, g, "period-supersede", "storm_period_supersede", "supersede a return")
    cmd.add_argument("--note", default="")
    cmd = code_leaf(
        leaf, g, "investigation-open", "storm_investigation_open", "open a dry-spill case"
    )
    cmd.add_argument("--overflow", required=True)
    cmd.add_argument("--opened-on", required=True)
    cmd.add_argument("--due-on", required=True)
    cmd.add_argument("--owner", default="")
    cmd = leaf(g, "investigation-list", "storm_investigation_list", "list dry-spill cases")
    status_filter(cmd, storm_investigations.STATUSES)
    cmd.add_argument("--catchment")
    cmd.add_argument("--as-of")
    cmd = code_leaf(
        leaf, g, "investigation-show", "storm_investigation_show", "show a dry-spill case"
    )
    cmd.add_argument("--as-of")
    cmd = code_leaf(
        leaf, g, "investigation-status", "storm_investigation_status", "move a dry-spill case"
    )
    cmd.add_argument("status", choices=storm_investigations.STATUSES)
    cmd.add_argument("--root-cause", choices=storm_investigations.ROOT_CAUSES)
    cmd.add_argument("--finding")
    cmd.add_argument("--owner")
    cmd.add_argument("--closed-on")
    cmd = leaf(g, "classification", "storm_classification", "classify one catchment")
    cmd.add_argument("--catchment", required=True)
    _period(cmd)
    _plant_period(
        leaf, g, "rainfall-adjusted", "storm_rainfall_adjusted", "spills per 100mm of rain"
    )
    code_leaf(leaf, g, "completeness", "storm_completeness", "score return completeness")
    _plant_period(leaf, g, "dry-spills", "storm_dry_spills", "dry spills and investigations")
    cmd = _plant_period(leaf, g, "watchlist", "storm_watchlist", "compliance watchlist")
    cmd.add_argument("--as-of")
    _plant_period(leaf, g, "summary", "storm_summary", "plant compliance summary")
    cmd = leaf(g, "trend", "storm_trend", "monthly compliance trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", "storm_compare", "rank plants rainfall-adjusted")
    _period(cmd)
    _plant_period(
        leaf, g, "catchment-compare", "storm_catchment_compare", "rank catchments of a plant"
    )
    cmd = leaf(g, "year-on-year", "storm_year_on_year", "year against previous year")
    plant_arg(cmd, required=True)
    cmd.add_argument("--year", type=int, required=True)
