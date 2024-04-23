"""Argument definitions for plant-operations commands.

Covers plants and treatment units, assets, discharge permits, sampling
and removal efficiency, and chemical stock. Shared argument helpers for
the other parser modules live here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
from typing import Any

from settlepoint import specs

Leaf = Callable[[Any, str, str, str], argparse.ArgumentParser]
Group = Callable[[str, str], Any]


def code_arg(cmd: argparse.ArgumentParser) -> None:
    """Positional entity code, present on most leaf commands."""
    cmd.add_argument("code")


def code_leaf(
    leaf: Leaf, parent: Any, name: str, handler: str, help_text: str
) -> argparse.ArgumentParser:
    """A leaf command whose first argument is the entity code."""
    cmd = leaf(parent, name, handler, help_text)
    code_arg(cmd)
    return cmd


def plant_arg(cmd: argparse.ArgumentParser, *, required: bool = False) -> None:
    cmd.add_argument("--plant", required=required)


def status_arg(cmd: argparse.ArgumentParser, choices: Iterable[str]) -> None:
    """Positional target status for a status-change command."""
    cmd.add_argument("status", choices=tuple(choices))


def status_filter(cmd: argparse.ArgumentParser, choices: Iterable[str]) -> None:
    cmd.add_argument("--status", choices=tuple(choices))


def register_operations(sub: Any, leaf: Leaf, group: Group) -> None:
    leaf(sub, "init", "init", "create or verify the database")
    leaf(sub, "version", "version", "print the version")
    leaf(sub, "health", "health", "database health and status")
    cmd = leaf(sub, "metrics", "metrics", "operational metrics for monitoring")
    cmd.add_argument("--format", choices=("json", "prometheus"), default="json")
    cmd = leaf(sub, "data-quality", "data_quality", "data-quality audit worklist")
    cmd.add_argument("--as-of")
    cmd.add_argument("--stale-days", type=int, default=30)

    g = group("plant", "treatment plants")
    cmd = code_leaf(leaf, g, "add", "plant_add", "add a plant")
    cmd.add_argument("name")
    cmd.add_argument("--design-flow-m3d", type=float, required=True)
    cmd = leaf(g, "list", "plant_list", "list plants")
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "plant_show", "show a plant")
    cmd = code_leaf(leaf, g, "status", "plant_status", "change plant status")
    status_arg(cmd, specs.PLANT_STATUSES)
    code_leaf(leaf, g, "capacity", "plant_capacity", "capacity and bottleneck")

    g = group("unit", "process units")
    cmd = code_leaf(leaf, g, "add", "unit_add", "add a process unit")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.UNIT_KINDS)
    cmd.add_argument("--capacity-m3d", type=float, required=True)
    cmd = leaf(g, "list", "unit_list", "list process units")
    plant_arg(cmd)
    status_filter(cmd, specs.UNIT_STATUSES)
    cmd = code_leaf(leaf, g, "status", "unit_status", "change unit status")
    status_arg(cmd, specs.UNIT_STATUSES)

    g = group("asset", "equipment assets")
    cmd = code_leaf(leaf, g, "add", "asset_add", "add an asset")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.ASSET_KINDS)
    cmd.add_argument("--unit")
    cmd.add_argument("--criticality", default="medium", choices=specs.CRITICALITIES)
    cmd.add_argument("--installed-on")
    cmd.add_argument("--next-service-on")
    cmd = leaf(g, "list", "asset_list", "list assets")
    plant_arg(cmd)
    status_filter(cmd, specs.ASSET_STATUSES)
    cmd.add_argument("--criticality", choices=specs.CRITICALITIES)
    code_leaf(leaf, g, "show", "asset_show", "show an asset")
    cmd = code_leaf(leaf, g, "status", "asset_status", "change asset status")
    status_arg(cmd, specs.ASSET_STATUSES)
    cmd = code_leaf(leaf, g, "service", "asset_service", "record a service")
    cmd.add_argument("--next-service-on", required=True)
    cmd = leaf(g, "service-due", "asset_service_due", "assets due for service")
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "financials", "asset_financials", "record asset cost and useful life")
    cmd.add_argument("--purchase-cost", required=True, help="USD, e.g. 12500.00")
    cmd.add_argument("--useful-life-years", type=float, required=True)
    cmd.add_argument("--residual-value", default="0")
    cmd.add_argument("--replacement-cost", default="0")
    cmd = code_leaf(leaf, g, "depreciation", "asset_depreciation", "asset book value and life")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "forecast", "asset_forecast", "replacement cost forecast by year")
    plant_arg(cmd)
    cmd.add_argument("--horizon-years", type=int, default=10)
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "assess", "asset_assess", "record a condition grade (1-5)")
    cmd.add_argument("--asset", required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--grade", type=int, required=True, choices=(1, 2, 3, 4, 5))
    cmd.add_argument("--inspector", default="")
    cmd.add_argument("--notes", default="")
    cmd = code_leaf(leaf, g, "condition", "asset_condition", "condition history and life")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "condition-overview", "condition_overview", "latest grades by plant")
    plant_arg(cmd)
    cmd = code_leaf(leaf, g, "pump-record", "pump_record", "log a pump's daily run")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--run-hours", type=float, required=True)
    cmd.add_argument("--starts", type=int, default=0)
    cmd.add_argument("--volume-m3", type=float, default=0.0)
    cmd.add_argument("--energy-kwh", type=float, default=0.0)
    cmd = leaf(g, "pump-runs", "pump_runs", "list pump run logs")
    cmd.add_argument("--asset")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "pump-efficiency", "pump_efficiency", "specific energy per pump")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "duty-balance", "pump_duty_balance", "run-hour sharing across pumps")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "generator-test", "generator_test_add", "log a standby generator test")
    cmd.add_argument("code")
    cmd.add_argument("--asset", required=True)
    cmd.add_argument("--tested-on", required=True)
    cmd.add_argument("--load-pct", type=float, required=True)
    cmd.add_argument("--duration-min", type=float, required=True)
    cmd.add_argument("--fuel-litres", type=float, default=0.0)
    cmd.add_argument("--fuel-tank-litres", type=float)
    cmd.add_argument("--failed-to-start", action="store_true")
    cmd.add_argument("--transferred", action="store_true")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "generator-tests", "generator_tests", "list generator tests")
    cmd.add_argument("--asset")
    cmd.add_argument("--failures-only", action="store_true")
    cmd = leaf(g, "generator-compliance", "generator_compliance", "test currency and autonomy")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd = leaf(g, "vibration-record", "vibration_record", "record a vibration reading")
    cmd.add_argument("code")
    cmd.add_argument("--asset", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--velocity-mm-s", type=float, required=True)
    cmd.add_argument("--bearing-temperature-c", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "vibration-readings", "vibration_readings", "list vibration readings")
    cmd.add_argument("--asset")
    cmd = leaf(g, "vibration-summary", "vibration_summary", "latest zone and trend per asset")
    plant_arg(cmd)


def register_operations_tail(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("alarm", "alarm management")
    cmd = code_leaf(leaf, g, "raise", "alarm_raise", "raise an alarm")
    plant_arg(cmd, required=True)
    cmd.add_argument("--source", required=True)
    cmd.add_argument("--severity", default="medium", choices=specs.ALARM_SEVERITIES)
    cmd.add_argument("--message", default="")
    cmd.add_argument("--asset")
    cmd.add_argument("--raised-at")
    cmd = leaf(g, "list", "alarm_list", "list alarms")
    plant_arg(cmd)
    status_filter(cmd, specs.ALARM_STATUSES)
    cmd.add_argument("--severity", choices=specs.ALARM_SEVERITIES)
    cmd = code_leaf(leaf, g, "acknowledge", "alarm_acknowledge", "acknowledge an alarm")
    cmd.add_argument("--at")
    cmd = code_leaf(leaf, g, "shelve", "alarm_shelve", "shelve an alarm for a few hours")
    cmd.add_argument("--hours", type=float, required=True)
    cmd.add_argument("--at")
    cmd = code_leaf(leaf, g, "clear", "alarm_clear", "clear an alarm")
    cmd.add_argument("--at")
    cmd = leaf(g, "summary", "alarm_summary", "escalations and response times")
    plant_arg(cmd)
    cmd.add_argument("--as-of")

    g = group("odour", "odour complaints")
    cmd = code_leaf(leaf, g, "add", "odour_add", "record an odour complaint")
    plant_arg(cmd, required=True)
    cmd.add_argument("--received-at", required=True)
    cmd.add_argument("--complainant", default="")
    cmd.add_argument("--location", default="")
    cmd.add_argument("--source", default="unknown", choices=specs.ODOUR_SOURCES)
    cmd.add_argument("--intensity", type=int, default=3)
    cmd.add_argument("--wind-direction", default="")
    cmd.add_argument("--description", default="")
    cmd = leaf(g, "list", "odour_list", "list odour complaints")
    plant_arg(cmd)
    status_filter(cmd, specs.ODOUR_STATUSES)
    cmd.add_argument("--source", choices=specs.ODOUR_SOURCES)
    cmd = code_leaf(leaf, g, "transition", "odour_transition", "move an odour complaint")
    status_arg(cmd, specs.ODOUR_STATUSES)
    cmd.add_argument("--at")
    cmd.add_argument("--resolution", default="")
    cmd = leaf(g, "summary", "odour_summary", "hotspots and response times")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
