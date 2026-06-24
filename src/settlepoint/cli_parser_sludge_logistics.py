"""Argument definitions for sludge storage, fleet and logistics runs."""

from __future__ import annotations

from typing import Any

from settlepoint import sludge_logistics, sludge_logistics_runs, sludge_vehicles
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    SINCE_REQUIRED,
    UNTIL,
    UNTIL_REQUIRED,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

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
        Arg("--status", sludge_vehicles.VEHICLE_STATUSES),
    ),
    Command("vehicle-show", "sludge_logistics_vehicle_show", "show a haul vehicle", CODE),
    Command(
        "vehicle-status",
        "sludge_logistics_vehicle_status",
        "change vehicle status",
        CODE,
        Arg("status", sludge_vehicles.VEHICLE_STATUSES),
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

_RUNS_AND_REPORTS = (
    Command(
        "run-create",
        "sludge_logistics_run_create",
        "open a logistics run",
        CODE,
        Arg("--week-start", True),
        Arg("--objective", sludge_logistics_runs.OBJECTIVES, "cost"),
        PLANT,
        Arg("--carbon-cents-per-kg", 0),
    ),
    Command(
        "run-list",
        "sludge_logistics_run_list",
        "list logistics runs",
        PLANT,
        Arg("--status", sludge_logistics_runs.RUN_STATUSES),
        "--week-start",
    ),
    Command("run-show", "sludge_logistics_run_show", "show a logistics run", CODE),
    Command("run-build", "sludge_logistics_run_build", "optimise a draft run", CODE),
    Command("run-freeze", "sludge_logistics_run_freeze", "freeze a built run", CODE),
    Command("run-cancel", "sludge_logistics_run_cancel", "cancel a logistics run", CODE),
    Command(
        "delivery-record",
        "sludge_logistics_delivery_record",
        "record a delivered load",
        Arg("--assignment", True),
        Arg("--actual-wet-tonnes", float, True),
        Arg("--actual-cost", True),
        Arg("--delivered-on", True),
    ),
    Command(
        "fleet-schedule",
        "sludge_logistics_fleet_schedule",
        "vehicle loads against availability",
        Arg("--week-start", True),
        "--vehicle",
    ),
    Command(
        "consolidation",
        "sludge_logistics_consolidation",
        "load fill and consolidation",
        Arg("--run", True),
    ),
    Command(
        "backhaul",
        "sludge_logistics_backhaul",
        "backhaul opportunities for a run",
        Arg("--run", True),
    ),
    Command(
        "run-compare",
        "sludge_logistics_run_compare",
        "compare two runs as alternatives",
        Arg("--run", True),
        Arg("--other", True),
    ),
    Command(
        "run-variance",
        "sludge_logistics_run_variance",
        "planned versus delivered",
        Arg("--run", True),
    ),
    Command(
        "summary",
        "sludge_logistics_summary",
        "weekly logistics summary",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command("trend", "sludge_logistics_trend", "monthly logistics trend", PLANT_REQUIRED),
    Command(
        "compare",
        "sludge_logistics_compare",
        "rank plants by cost per dry tonne",
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "watchlist", "sludge_logistics_watchlist", "storage, ageing and outlet watchlist", AS_OF
    ),
)

_SLUDGE_LOGISTICS = CommandGroup(
    "sludge-logistics",
    "sludge storage, haul fleet and logistics optimisation",
    *_STORAGE_AND_FLEET,
    *_RUNS_AND_REPORTS,
)


def register_sludge_logistics(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _SLUDGE_LOGISTICS)
