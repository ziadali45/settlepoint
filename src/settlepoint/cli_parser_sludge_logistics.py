"""Argument definitions for sludge storage, fleet and logistics runs."""

from __future__ import annotations

from typing import Any

from settlepoint import sludge_logistics, sludge_logistics_runs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    register_leaf,
)

P = "sludge_logistics"

_STORAGE_AND_FLEET = (
    Command(
        "storage-add",
        "sludge_logistics_storage_add",
        "register a storage unit",
        CODE,
        PLANT_REQUIRED,
        Arg("--name", True),
        Arg("--kind", sludge_logistics.STORAGE_KINDS, True),
        Arg("--capacity-wet-tonnes", float, True),
    ),
    Command(
        "storage-list",
        "sludge_logistics_storage_list",
        "list storage units",
        PLANT,
        Arg("--status", sludge_logistics.STORAGE_STATUSES),
        Arg("--kind", sludge_logistics.STORAGE_KINDS),
    ),
    Command("storage-show", "sludge_logistics_storage_show", "show a storage unit", CODE),
    Command(
        "storage-status",
        "sludge_logistics_storage_status",
        "change storage status",
        CODE,
        Arg("status", sludge_logistics.STORAGE_STATUSES),
    ),
    Command(
        "level-record",
        "sludge_logistics_level_record",
        "record a storage level",
        CODE,
        Arg("--storage", True),
        Arg("--read-on", True),
        Arg("--level-wet-tonnes", float, True),
        Arg("--source", sludge_logistics.LEVEL_SOURCES, "measured"),
    ),
    Command(
        "storage-forecast",
        "sludge_logistics_storage_forecast",
        "days of storage forecast",
        PLANT_REQUIRED,
        AS_OF,
        Arg("--lookback-days", 28),
    ),
    Command(
        "vehicle-add",
        "sludge_logistics_vehicle_add",
        "register a haul vehicle",
        CODE,
        PLANT_REQUIRED,
        Arg("--name", True),
        Arg("--capacity-wet-tonnes", float, True),
        Arg("--min-dry-solids-pct", float, True),
        Arg("--max-dry-solids-pct", float, True),
        Arg("--fixed-per-load", "0"),
        Arg("--cost-per-km", "0"),
        Arg("--co2-kg-per-km", 0.0),
        Arg("--max-loads-per-day", 1),
    ),
    Command(
        "vehicle-list",
        "sludge_logistics_vehicle_list",
        "list haul vehicles",
        PLANT,
        Arg("--status", sludge_logistics.VEHICLE_STATUSES),
    ),
    Command("vehicle-show", "sludge_logistics_vehicle_show", "show a haul vehicle", CODE),
    Command(
        "vehicle-status",
        "sludge_logistics_vehicle_status",
        "change vehicle status",
        CODE,
        Arg("status", sludge_logistics.VEHICLE_STATUSES),
    ),
    Command(
        "availability-set",
        "sludge_logistics_availability_set",
        "state vehicle availability",
        CODE,
        Arg("--vehicle", True),
        Arg("--available-on", True),
        Arg("--loads-available", int, True),
    ),
    Command(
        "availability-list",
        "sludge_logistics_availability_list",
        "list vehicle availability",
        Arg("--vehicle", True),
        SINCE,
        UNTIL,
    ),
)


def register_sludge_logistics(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("sludge-logistics", "sludge storage, haul fleet and logistics optimisation")
    for command in _STORAGE_AND_FLEET:
        register_leaf(leaf, g, command)
    _runs_and_reports(leaf, g)


def _runs_and_reports(leaf: Leaf, g: Any) -> None:
    cmd = code_leaf(leaf, g, "run-create", f"{P}_run_create", "open a logistics run")
    cmd.add_argument("--week-start", required=True)
    cmd.add_argument("--objective", choices=sludge_logistics_runs.OBJECTIVES, default="cost")
    plant_arg(cmd)
    cmd.add_argument("--carbon-cents-per-kg", type=int, default=0)
    cmd = leaf(g, "run-list", f"{P}_run_list", "list logistics runs")
    plant_arg(cmd)
    status_filter(cmd, sludge_logistics_runs.RUN_STATUSES)
    cmd.add_argument("--week-start")
    code_leaf(leaf, g, "run-show", f"{P}_run_show", "show a logistics run")
    code_leaf(leaf, g, "run-build", f"{P}_run_build", "optimise a draft run")
    code_leaf(leaf, g, "run-freeze", f"{P}_run_freeze", "freeze a built run")
    code_leaf(leaf, g, "run-cancel", f"{P}_run_cancel", "cancel a logistics run")
    cmd = leaf(g, "delivery-record", f"{P}_delivery_record", "record a delivered load")
    cmd.add_argument("--assignment", required=True)
    cmd.add_argument("--actual-wet-tonnes", type=float, required=True)
    cmd.add_argument("--actual-cost", required=True)
    cmd.add_argument("--delivered-on", required=True)
    cmd = leaf(g, "fleet-schedule", f"{P}_fleet_schedule", "vehicle loads against availability")
    cmd.add_argument("--week-start", required=True)
    cmd.add_argument("--vehicle")
    cmd = leaf(g, "consolidation", f"{P}_consolidation", "load fill and consolidation")
    cmd.add_argument("--run", required=True)
    cmd = leaf(g, "backhaul", f"{P}_backhaul", "backhaul opportunities for a run")
    cmd.add_argument("--run", required=True)
    cmd = leaf(g, "run-compare", f"{P}_run_compare", "compare two runs as alternatives")
    cmd.add_argument("--run", required=True)
    cmd.add_argument("--other", required=True)
    cmd = leaf(g, "run-variance", f"{P}_run_variance", "planned versus delivered")
    cmd.add_argument("--run", required=True)
    cmd = leaf(g, "summary", f"{P}_summary", "weekly logistics summary")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "trend", f"{P}_trend", "monthly logistics trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{P}_compare", "rank plants by cost per dry tonne")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "watchlist", f"{P}_watchlist", "storage, ageing and outlet watchlist")
    cmd.add_argument("--as-of")
