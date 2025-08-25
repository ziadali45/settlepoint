"""Argument definitions for sludge storage, fleet and logistics runs."""

from __future__ import annotations

from typing import Any

from settlepoint import sludge_logistics
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter

P = "sludge_logistics"


def _storage_and_fleet(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "storage-add", f"{P}_storage_add", "register a storage unit")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=sludge_logistics.STORAGE_KINDS)
    cmd.add_argument("--capacity-wet-tonnes", type=float, required=True)
    cmd = leaf(g, "storage-list", f"{P}_storage_list", "list storage units")
    plant_arg(cmd)
    status_filter(cmd, sludge_logistics.STORAGE_STATUSES)
    cmd.add_argument("--kind", choices=sludge_logistics.STORAGE_KINDS)
    code_leaf(leaf, g, "storage-show", f"{P}_storage_show", "show a storage unit")
    cmd = code_leaf(leaf, g, "storage-status", f"{P}_storage_status", "change storage status")
    cmd.add_argument("status", choices=sludge_logistics.STORAGE_STATUSES)
    cmd = code_leaf(leaf, g, "level-record", f"{P}_level_record", "record a storage level")
    cmd.add_argument("--storage", required=True)
    cmd.add_argument("--read-on", required=True)
    cmd.add_argument("--level-wet-tonnes", type=float, required=True)
    cmd.add_argument("--source", choices=sludge_logistics.LEVEL_SOURCES, default="measured")
    cmd = leaf(g, "storage-forecast", f"{P}_storage_forecast", "days of storage forecast")
    plant_arg(cmd, required=True)
    cmd.add_argument("--as-of")
    cmd.add_argument("--lookback-days", type=int, default=28)
    cmd = code_leaf(leaf, g, "vehicle-add", f"{P}_vehicle_add", "register a haul vehicle")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--capacity-wet-tonnes", type=float, required=True)
    cmd.add_argument("--min-dry-solids-pct", type=float, required=True)
    cmd.add_argument("--max-dry-solids-pct", type=float, required=True)
    cmd.add_argument("--fixed-per-load", default="0")
    cmd.add_argument("--cost-per-km", default="0")
    cmd.add_argument("--co2-kg-per-km", type=float, default=0.0)
    cmd.add_argument("--max-loads-per-day", type=int, default=1)
    cmd = leaf(g, "vehicle-list", f"{P}_vehicle_list", "list haul vehicles")
    plant_arg(cmd)
    status_filter(cmd, sludge_logistics.VEHICLE_STATUSES)
    code_leaf(leaf, g, "vehicle-show", f"{P}_vehicle_show", "show a haul vehicle")
    cmd = code_leaf(leaf, g, "vehicle-status", f"{P}_vehicle_status", "change vehicle status")
    cmd.add_argument("status", choices=sludge_logistics.VEHICLE_STATUSES)
    cmd = code_leaf(
        leaf, g, "availability-set", f"{P}_availability_set", "state vehicle availability"
    )
    cmd.add_argument("--vehicle", required=True)
    cmd.add_argument("--available-on", required=True)
    cmd.add_argument("--loads-available", type=int, required=True)
    cmd = leaf(g, "availability-list", f"{P}_availability_list", "list vehicle availability")
    cmd.add_argument("--vehicle", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def register_sludge_logistics(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("sludge-logistics", "sludge storage, haul fleet and logistics optimisation")
    _storage_and_fleet(leaf, g)
