"""Argument definitions for CHP dispatch and heat-recovery planning."""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint import dispatch, heat_recovery
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _floats(cmd: argparse.ArgumentParser, *names: str, default: float | None = None) -> None:
    for name in names:
        if default is None:
            cmd.add_argument(name, type=float, required=True)
        else:
            cmd.add_argument(name, type=float, default=default)


def _window(cmd: argparse.ArgumentParser, *, required: bool = False) -> None:
    cmd.add_argument("--since", required=required)
    cmd.add_argument("--until", required=required)


def register_energy_plan(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("dispatch", "CHP unit dispatch planning")
    cmd = code_leaf(leaf, g, "unit-add", "dispatch_unit_add", "register a CHP unit")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--capacity-kw", type=float, required=True)
    cmd.add_argument("--min-load-pct", type=float, default=50.0)
    cmd.add_argument("--min-run-hours", type=int, default=2)
    cmd.add_argument("--start-cost", default="0")
    cmd.add_argument("--heat-ratio", type=float, default=1.1)
    cmd = code_leaf(leaf, g, "unit-curve", "dispatch_unit_curve", "set a unit efficiency curve")
    cmd.add_argument(
        "--points", required=True, help="load:efficiency pairs, e.g. 50:30,75:36,100:40"
    )
    cmd = leaf(g, "unit-list", "dispatch_unit_list", "list CHP units")
    plant_arg(cmd)
    status_filter(cmd, dispatch.UNIT_STATUSES)
    code_leaf(leaf, g, "unit-show", "dispatch_unit_show", "show a CHP unit")
    cmd = code_leaf(leaf, g, "unit-status", "dispatch_unit_status", "change a CHP unit status")
    cmd.add_argument("status", choices=dispatch.UNIT_STATUSES)
    cmd = code_leaf(leaf, g, "plan", "dispatch_plan", "plan a day of CHP dispatch")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    _floats(cmd, "--gas-m3", "--methane-pct", "--heat-demand-kwh", "--site-demand-kwh")
    cmd.add_argument("--import-price", required=True, help="USD per kWh")
    cmd.add_argument("--export-price", required=True, help="USD per kWh")
    cmd.add_argument("--heat-value", required=True, help="USD per kWh of useful heat")
    cmd.add_argument("--peak-import-price", help="USD per kWh in the peak window")
    cmd.add_argument("--peak-start-hour", type=int)
    cmd.add_argument("--peak-end-hour", type=int)
    code_leaf(leaf, g, "plan-show", "dispatch_plan_show", "show a dispatch plan")
    cmd = leaf(g, "plan-list", "dispatch_plan_list", "list dispatch plans")
    plant_arg(cmd)
    _window(cmd)
    cmd = code_leaf(leaf, g, "actual", "dispatch_actual", "record actuals against a plan")
    _floats(cmd, "--gas-m3", "--electricity-kwh", "--heat-kwh", "--import-kwh", "--export-kwh")
    cmd.add_argument("--starts", type=int, required=True)
    cmd.add_argument("--start-cost", default="0")
    code_leaf(leaf, g, "variance", "dispatch_variance", "plan versus actual variance")
    cmd = leaf(g, "summary", "dispatch_summary", "dispatch plans and actual coverage")
    plant_arg(cmd, required=True)
    _window(cmd, required=True)
    cmd = leaf(g, "compare", "dispatch_compare", "rank plants by net value per m3")
    _window(cmd, required=True)

    g = group("heat", "digester heat recovery planning")
    cmd = code_leaf(leaf, g, "source-add", "heat_source_add", "register a heat source")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=heat_recovery.SOURCE_KINDS)
    cmd.add_argument("--capacity-kw", type=float, required=True)
    cmd.add_argument("--recovery-efficiency-pct", type=float, required=True)
    cmd = leaf(g, "source-list", "heat_source_list", "list heat sources")
    plant_arg(cmd)
    status_filter(cmd, heat_recovery.SOURCE_STATUSES)
    cmd = code_leaf(leaf, g, "source-status", "heat_source_status", "change a heat source status")
    cmd.add_argument("status", choices=heat_recovery.SOURCE_STATUSES)
    cmd = code_leaf(leaf, g, "sink-add", "heat_sink_add", "register a heat sink")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=heat_recovery.SINK_KINDS)
    cmd.add_argument("--demand-kw", type=float, required=True)
    cmd.add_argument("--priority", type=int, default=3)
    cmd = leaf(g, "sink-list", "heat_sink_list", "list heat sinks")
    plant_arg(cmd)
    status_filter(cmd, heat_recovery.SINK_STATUSES)
    cmd = code_leaf(leaf, g, "sink-status", "heat_sink_status", "change a heat sink status")
    cmd.add_argument("status", choices=heat_recovery.SINK_STATUSES)
    cmd = leaf(g, "record", "heat_record", "record a daily heat balance")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--ambient-temp-c", type=float, required=True)
    _floats(
        cmd,
        "--jacket-kwh",
        "--exhaust-kwh",
        "--effluent-kwh",
        "--sludge-demand-kwh",
        "--building-demand-kwh",
        "--other-demand-kwh",
        "--boiler-heat-kwh",
        default=0.0,
    )
    cmd.add_argument("--boiler-efficiency-pct", type=float, default=85.0)
    cmd = leaf(g, "days", "heat_days", "list daily heat balances")
    plant_arg(cmd)
    _window(cmd)
    cmd = leaf(g, "summary", "heat_summary", "heat recovery effectiveness summary")
    plant_arg(cmd, required=True)
    _window(cmd)
    cmd = leaf(g, "trend", "heat_trend", "monthly heat recovery effectiveness")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", "heat_compare", "rank plants by heat effectiveness")
    _window(cmd, required=True)
    cmd = leaf(g, "capacity", "heat_capacity", "recoverable capacity versus sink demand")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "cold-snap", "heat_cold_snap", "boiler need at a forecast temperature")
    plant_arg(cmd, required=True)
    cmd.add_argument("--forecast-temp-c", type=float, required=True)
