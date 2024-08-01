"""Argument definitions for drought and CSO forecast commands.

Drought commands manage low-flow plans and stage history; CSO
commands manage spill profiles and frozen forecasts. Both read
catchments, so they register together as the flow-risk area.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg


def _storm_args(cmd: Any) -> None:
    cmd.add_argument("--rainfall-mm", type=float, required=True)
    cmd.add_argument("--duration-hours", type=float, required=True)
    cmd.add_argument("--wetness-index", type=float, default=0.5)


def _plan_arg(cmd: Any, *, required: bool = True) -> None:
    cmd.add_argument("--plan", required=required)


def _profile_arg(cmd: Any, *, required: bool = True) -> None:
    cmd.add_argument("--profile", required=required)


def register_flow(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("drought", "drought and low-flow management")
    cmd = code_leaf(leaf, g, "plan-add", "drought_plan_add", "add a drought plan")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--normal-flow-m3d", type=float, required=True)
    cmd.add_argument("--watch-flow-m3d", type=float, required=True)
    cmd.add_argument("--restriction-flow-m3d", type=float, required=True)
    cmd.add_argument("--severe-flow-m3d", type=float, required=True)
    cmd.add_argument("--trunk-diameter-mm", type=int, required=True)
    cmd.add_argument("--min-velocity-ms", type=float, default=0.75)
    cmd.add_argument("--expected-per-capita-lpd", type=float, default=150.0)
    cmd = leaf(g, "plans", "drought_plans", "list drought plans")
    cmd.add_argument("--catchment")
    cmd.add_argument("--status", choices=specs.DROUGHT_PLAN_STATUSES)
    code_leaf(leaf, g, "plan-show", "drought_plan_show", "show a drought plan")
    cmd = code_leaf(leaf, g, "plan-status", "drought_plan_status", "suspend or reactivate")
    status_arg(cmd, specs.DROUGHT_PLAN_STATUSES)
    cmd = code_leaf(leaf, g, "observe", "drought_observe", "record a low-flow observation")
    _plan_arg(cmd)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--rainfall-mm", type=float, default=0.0)
    cmd.add_argument("--temperature-c", type=float, default=15.0)
    cmd.add_argument("--flushed", action="store_true")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "observations", "drought_observations", "list low-flow observations")
    _plan_arg(cmd, required=False)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "assess", "drought_assess", "escalation and flushing advice")
    _plan_arg(cmd)
    cmd = code_leaf(leaf, g, "stage-set", "drought_stage_set", "move the drought stage")
    _plan_arg(cmd)
    cmd.add_argument("--stage", required=True, choices=specs.DROUGHT_STAGES)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--reason", required=True)
    cmd = leaf(g, "stage-history", "drought_stage_history", "recorded stage changes")
    _plan_arg(cmd)
    for name, handler, help_text in (
        ("water-balance", "drought_water_balance", "dry flow vs expected sanitary flow"),
        ("summary", "drought_summary", "period stage and risk-day totals"),
    ):
        cmd = leaf(g, name, handler, help_text)
        _plan_arg(cmd)
        cmd.add_argument("--since")
        cmd.add_argument("--until")
    cmd = leaf(g, "trend", "drought_trend", "monthly flow and stage trend")
    _plan_arg(cmd)
    cmd = leaf(g, "compare", "drought_compare", "plans ranked driest first")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    _register_cso(leaf, group)


def _register_cso(leaf: Leaf, group: Group) -> None:
    g = group("cso", "combined sewer overflow spill forecasting")
    cmd = code_leaf(leaf, g, "profile-add", "cso_profile_add", "add a CSO profile")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--pass-forward-m3h", type=float, required=True)
    cmd.add_argument("--dry-weather-flow-m3h", type=float, required=True)
    cmd.add_argument("--storage-m3", type=float, required=True)
    cmd.add_argument("--runoff-coefficient", type=float, required=True)
    cmd.add_argument("--consent-spills-per-year", type=int, required=True)
    cmd.add_argument("--receiving-water", default="")
    cmd = leaf(g, "profiles", "cso_profiles", "list CSO profiles")
    cmd.add_argument("--catchment")
    cmd.add_argument("--status", choices=specs.CSO_PROFILE_STATUSES)
    code_leaf(leaf, g, "profile-show", "cso_profile_show", "show a CSO profile")
    cmd = code_leaf(leaf, g, "profile-status", "cso_profile_status", "suspend or reactivate")
    status_arg(cmd, specs.CSO_PROFILE_STATUSES)
    cmd = leaf(g, "assess", "cso_assess", "spill risk for one storm")
    _profile_arg(cmd)
    _storm_args(cmd)
    cmd = code_leaf(leaf, g, "forecast-add", "cso_forecast_add", "freeze a spill forecast")
    _profile_arg(cmd)
    cmd.add_argument("--issued-at", required=True)
    cmd.add_argument("--starts-at", required=True)
    _storm_args(cmd)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "forecasts", "cso_forecasts", "list spill forecasts")
    _profile_arg(cmd, required=False)
    cmd.add_argument("--status", choices=specs.CSO_FORECAST_STATUSES)
    code_leaf(leaf, g, "forecast-show", "cso_forecast_show", "show a spill forecast")
    cmd = code_leaf(leaf, g, "verify", "cso_verify", "verify against what spilled")
    cmd.add_argument("--verified-at", required=True)
    cmd.add_argument("--overflow-event")
    cmd.add_argument("--actual-spill-m3", type=float)
    cmd.add_argument("--actual-duration-hours", type=float)
    cmd = leaf(g, "watchlist", "cso_watchlist", "profiles ranked by spill risk")
    _storm_args(cmd)
    plant_arg(cmd)
    cmd = leaf(g, "scenario", "cso_scenario", "storage, transfer or uplift scenario")
    _profile_arg(cmd)
    _storm_args(cmd)
    cmd.add_argument("--extra-storage-m3", type=float, default=0.0)
    cmd.add_argument("--transfer-m3h", type=float, default=0.0)
    cmd.add_argument("--rainfall-uplift-pct", type=float, default=0.0)
    cmd = leaf(g, "accuracy", "cso_accuracy", "verified forecast accuracy")
    _profile_arg(cmd, required=False)
    cmd = leaf(g, "summary", "cso_summary", "forecasts and consent headroom")
    _profile_arg(cmd)
    cmd.add_argument("--year", type=int, required=True)
