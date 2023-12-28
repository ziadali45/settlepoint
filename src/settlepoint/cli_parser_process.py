"""Argument definitions for process-control commands.

Nutrient, membrane, sludge-age and clarifier control, storm-tank
storage, and the other treatment-process areas register here so
the analytics parser stays about reporting over recorded data.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def register_process(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("storm-tank", "storm-tank storage and emptying")
    cmd = code_leaf(leaf, g, "add", "storm_tank_add", "add a storm tank")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--capacity-m3", type=float, required=True)
    cmd.add_argument("--max-emptying-rate-m3h", type=float, required=True)
    cmd.add_argument("--surface-area-m2", type=float)
    cmd.add_argument("--empty-within-hours", type=float, default=24.0)
    cmd = leaf(g, "list", "storm_tank_list", "list storm tanks")
    plant_arg(cmd)
    status_filter(cmd, specs.STORM_TANK_STATUSES)
    code_leaf(leaf, g, "show", "storm_tank_show", "show a storm tank")
    cmd = code_leaf(leaf, g, "status", "storm_tank_status", "change tank status")
    status_arg(cmd, specs.STORM_TANK_STATUSES)
    cmd = code_leaf(leaf, g, "event", "storm_tank_event", "record a tank event")
    cmd.add_argument("tank")
    cmd.add_argument("kind", choices=specs.STORM_TANK_EVENT_KINDS)
    cmd.add_argument("--started-at", required=True)
    cmd.add_argument("--ended-at")
    cmd.add_argument("--volume-m3", type=float, default=0.0)
    cmd.add_argument("--rainfall-mm", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "events", "storm_tank_events", "list tank events")
    cmd.add_argument("--tank")
    cmd.add_argument("--kind", choices=specs.STORM_TANK_EVENT_KINDS)
    code_leaf(leaf, g, "summary", "storm_tank_summary", "fill, spill and emptying history")
    cmd = leaf(g, "readiness", "storm_tank_readiness", "available storage and overdue emptying")
    plant_arg(cmd, required=True)
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "emptying-plan", "storm_tank_emptying_plan", "hours to empty")
    cmd.add_argument("--available-rate-m3h", type=float, required=True)
    cmd = leaf(g, "capacity-check", "storm_tank_capacity_check", "storage vs forecast runoff")
    plant_arg(cmd, required=True)
    cmd.add_argument("--forecast-runoff-m3", type=float, required=True)
