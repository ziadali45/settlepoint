"""Argument definitions for dosing optimisation and permit forecasts.

Both areas are analytical: they read trial and lab history and
answer with a fitted curve or a projected breach. They register
together so the process parser stays about daily plant readings.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg


def _series_args(cmd: Any, *, dated: bool = False) -> None:
    """Plant/chemical/parameter triple identifying one trial series."""
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    if dated:
        cmd.add_argument("--since")
        cmd.add_argument("--until")


def register_dose(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("dose-opt", "chemical dosing optimisation from trials")
    cmd = code_leaf(leaf, g, "trial-add", "dose_opt_trial_add", "record a dose-response trial")
    _series_args(cmd)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--dose-mg-l", type=float, required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--influent-mg-l", type=float, required=True)
    cmd.add_argument("--effluent-mg-l", type=float, required=True)
    cmd.add_argument("--temperature-c", type=float, default=15.0)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "trials", "dose_opt_trials", "list dose-response trials")
    plant_arg(cmd)
    cmd.add_argument("--chemical")
    cmd.add_argument("--parameter", choices=specs.PARAMETERS)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "fit", "dose_opt_fit", "fitted dose-response curve")
    _series_args(cmd, dated=True)
    cmd = leaf(g, "recommend", "dose_opt_recommend", "dose for a target effluent")
    _series_args(cmd)
    cmd.add_argument("--influent-mg-l", type=float, required=True)
    cmd.add_argument("--target-mg-l", type=float, required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--current-dose-mg-l", type=float)
    cmd.add_argument("--temperature-c", type=float)
    cmd = leaf(g, "summary", "dose_opt_summary", "trial totals and unit cost")
    _series_args(cmd, dated=True)
    cmd = leaf(g, "trend", "dose_opt_trend", "monthly dose and removal trend")
    _series_args(cmd)
    cmd = leaf(g, "compare", "dose_opt_compare", "rank plants by cost per kg removed")
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)

    g = group("permit-forecast", "permit compliance breach forecasting")
    cmd = code_leaf(leaf, g, "forecast", "permit_forecast_forecast", "breach forecast for a limit")
    _limit_args(cmd)
    cmd = leaf(g, "watchlist", "permit_forecast_watchlist", "all active limits by risk")
    plant_arg(cmd)
    _window_args(cmd)
    cmd = code_leaf(leaf, g, "scenario", "permit_forecast_scenario", "load-reduction scenario")
    cmd.add_argument("--load-reduction-pct", type=float, required=True)
    _limit_args(cmd)
    cmd = code_leaf(leaf, g, "snapshot-add", "permit_forecast_snapshot_add", "freeze a forecast")
    cmd.add_argument("--permit", required=True)
    cmd.add_argument("--load-reduction-pct", type=float, default=0.0)
    cmd.add_argument("--note", default="")
    _limit_args(cmd)
    cmd = leaf(g, "snapshots", "permit_forecast_snapshots", "list forecast snapshots")
    cmd.add_argument("--permit")
    cmd.add_argument("--parameter", choices=specs.PARAMETERS)


def _window_args(cmd: Any) -> None:
    cmd.add_argument("--lookback-days", type=int, default=90)
    cmd.add_argument("--horizon-days", type=int, default=90)
    cmd.add_argument("--as-of")


def _limit_args(cmd: Any) -> None:
    """Parameter, averaging period and forecast windows for one limit."""
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--averaging", choices=specs.AVERAGING_PERIODS, default="daily")
    _window_args(cmd)
