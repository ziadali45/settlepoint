"""Argument definitions for CHP dispatch and heat-recovery planning."""

from __future__ import annotations

from typing import Any

from settlepoint import dispatch
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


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
    cmd.add_argument("--gas-m3", type=float, required=True)
    cmd.add_argument("--methane-pct", type=float, required=True)
    cmd.add_argument("--heat-demand-kwh", type=float, required=True)
    cmd.add_argument("--site-demand-kwh", type=float, required=True)
    cmd.add_argument("--import-price", required=True, help="USD per kWh")
    cmd.add_argument("--export-price", required=True, help="USD per kWh")
    cmd.add_argument("--heat-value", required=True, help="USD per kWh of useful heat")
    cmd.add_argument("--peak-import-price", help="USD per kWh in the peak window")
    cmd.add_argument("--peak-start-hour", type=int)
    cmd.add_argument("--peak-end-hour", type=int)
    code_leaf(leaf, g, "plan-show", "dispatch_plan_show", "show a dispatch plan")
    cmd = leaf(g, "plan-list", "dispatch_plan_list", "list dispatch plans")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "actual", "dispatch_actual", "record actuals against a plan")
    cmd.add_argument("--gas-m3", type=float, required=True)
    cmd.add_argument("--electricity-kwh", type=float, required=True)
    cmd.add_argument("--heat-kwh", type=float, required=True)
    cmd.add_argument("--import-kwh", type=float, required=True)
    cmd.add_argument("--export-kwh", type=float, required=True)
    cmd.add_argument("--starts", type=int, required=True)
    cmd.add_argument("--start-cost", default="0")
    code_leaf(leaf, g, "variance", "dispatch_variance", "plan versus actual variance")
    cmd = leaf(g, "summary", "dispatch_summary", "dispatch plans and actual coverage")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "compare", "dispatch_compare", "rank plants by net value per m3")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
