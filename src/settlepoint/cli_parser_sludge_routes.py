"""Argument definitions for sludge routes and wet weather.

Money arguments are decimal dollars (``--gate-fee 40.00``); the
handlers parse them to exact cents. Batch selection on plan
build repeats ``--batch``; omitting it plans every eligible
batch at the plant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def register_sludge_routes(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("sludge-route", "sludge disposal route planning")
    cmd = code_leaf(leaf, g, "outlet-add", "sludge_route_outlet_add", "add a disposal outlet")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("route", choices=specs.DISPOSAL_ROUTES)
    cmd.add_argument("--distance-km", type=float, required=True)
    cmd.add_argument("--weekly-capacity-wet-tonnes", type=float, required=True)
    cmd.add_argument("--gate-fee", required=True, help="USD per wet tonne")
    cmd.add_argument("--haul-rate", required=True, help="USD per tonne-kilometre")
    cmd.add_argument("--min-dry-solids-pct", type=float, required=True)
    cmd.add_argument("--max-dry-solids-pct", type=float, required=True)
    cmd = leaf(g, "outlets", "sludge_route_outlets", "list disposal outlets")
    plant_arg(cmd)
    status_filter(cmd, specs.SLUDGE_OUTLET_STATUSES)
    cmd.add_argument("--route", choices=specs.DISPOSAL_ROUTES)
    code_leaf(leaf, g, "outlet-show", "sludge_route_outlet_show", "show a disposal outlet")
    cmd = code_leaf(leaf, g, "outlet-status", "sludge_route_outlet_status", "change outlet status")
    status_arg(cmd, specs.SLUDGE_OUTLET_STATUSES)
    cmd = leaf(g, "quote", "sludge_route_quote", "price a batch at an outlet")
    cmd.add_argument("batch")
    cmd.add_argument("outlet")
    cmd.add_argument("--wet-tonnes", type=float)
    cmd = leaf(g, "alternatives", "sludge_route_alternatives", "rank outlets for a batch")
    cmd.add_argument("batch")
    cmd = code_leaf(leaf, g, "plan-add", "sludge_route_plan_add", "add a weekly route plan")
    plant_arg(cmd, required=True)
    cmd.add_argument("--week-start", required=True, help="Monday of the plan week")
    cmd = leaf(g, "plans", "sludge_route_plans", "list weekly route plans")
    plant_arg(cmd)
    status_filter(cmd, specs.SLUDGE_PLAN_STATUSES)
    cmd.add_argument("--week-start")
    code_leaf(leaf, g, "plan-show", "sludge_route_plan_show", "show a weekly route plan")
    cmd = code_leaf(leaf, g, "plan-build", "sludge_route_plan_build", "assign batches to outlets")
    cmd.add_argument("--batch", action="append", default=None)
    code_leaf(leaf, g, "plan-confirm", "sludge_route_plan_confirm", "confirm a built plan")
    code_leaf(leaf, g, "plan-cancel", "sludge_route_plan_cancel", "cancel a route plan")
    cmd = code_leaf(leaf, g, "actual", "sludge_route_actual", "record a delivered load")
    cmd.add_argument("--actual-wet-tonnes", type=float, required=True)
    cmd.add_argument("--actual-cost", required=True, help="USD total for the load")
    cmd.add_argument("--delivered-on", required=True)
    code_leaf(leaf, g, "variance", "sludge_route_variance", "planned versus delivered")
    cmd = leaf(g, "schedule", "sludge_route_schedule", "day-by-day loads for a plant-week")
    plant_arg(cmd, required=True)
    cmd.add_argument("--week-start", required=True)
    cmd = leaf(g, "utilisation", "sludge_route_utilisation", "outlet capacity use for a week")
    plant_arg(cmd, required=True)
    cmd.add_argument("--week-start", required=True)
