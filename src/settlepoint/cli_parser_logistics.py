"""Argument definitions for logistics commands.

Covers chemical purchase orders, tanker scheduling, sludge
landbank fields, screenings loads and septage receiving;
``cli_parser_resources`` registers these groups at their place in
the resource command order.
"""

from __future__ import annotations

from settlepoint import specs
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

_PURCHASE_ORDER = CommandGroup(
    "purchase-order",
    "chemical purchase orders",
    Command(
        "create",
        "po_create",
        "create a purchase order",
        CODE,
        PLANT_REQUIRED,
        Arg("--supplier", True),
        Arg("--line", list, True, help_text="'CHEMICAL|quantity|unit-cost-usd', repeatable"),
        "--expected-on",
    ),
    Command(
        "list",
        "po_list",
        "list purchase orders",
        PLANT,
        Arg("--status", specs.PURCHASE_ORDER_STATUSES),
    ),
    Command("show", "po_show", "show a purchase order", CODE),
    Command(
        "transition",
        "po_transition",
        "move a purchase order",
        CODE,
        Arg("status", specs.PURCHASE_ORDER_STATUSES),
        "--on-date",
    ),
    Command(
        "receive",
        "po_receive",
        "receive a line into stock",
        CODE,
        Arg("--line", int, True),
        Arg("--quantity", float, True),
        "--on-date",
    ),
    Command("late", "po_late", "orders past expected date", AS_OF),
)

_TANKER = CommandGroup(
    "tanker",
    "tanker scheduling for sludge and chemicals",
    Command(
        "add",
        "tanker_add",
        "register a tanker",
        CODE,
        "name",
        Arg("--capacity-m3", float, True),
        Arg("--compartments", 1),
        PLANT,
    ),
    Command("list", "tanker_list", "list tankers", Arg("--status", specs.TANKER_STATUSES)),
    Command(
        "status",
        "tanker_status",
        "change tanker status",
        CODE,
        Arg("status", specs.TANKER_STATUSES),
    ),
    Command(
        "schedule",
        "tanker_schedule",
        "schedule a tanker job",
        CODE,
        Arg("--tanker", True),
        PLANT_REQUIRED,
        Arg("--kind", specs.TANKER_JOB_KINDS, True),
        Arg("--on-date", True),
        Arg("--volume-m3", float, True),
        Arg("--window-start", "08:00"),
        Arg("--window-end", "16:00"),
        "--batch",
        "--chemical",
        Arg("--destination", ""),
        Arg("--note", ""),
    ),
    Command(
        "jobs",
        "tanker_jobs",
        "list tanker jobs",
        "--tanker",
        PLANT,
        Arg("--status", specs.TANKER_JOB_STATUSES),
        "--on-date",
    ),
    Command(
        "transition",
        "tanker_transition",
        "move a tanker job",
        CODE,
        Arg("status", specs.TANKER_JOB_STATUSES),
        Arg("--actual-volume-m3", float),
        "--completed-on",
    ),
    Command(
        "day-plan", "tanker_day_plan", "booked load per tanker for a day", Arg("--on-date", True)
    ),
    Command("summary", "tanker_summary", "volumes moved and overdue jobs", SINCE, UNTIL, AS_OF),
)

_LANDBANK = CommandGroup(
    "landbank",
    "sludge landbank fields and nutrient loading",
    Command(
        "field-add",
        "landbank_field_add",
        "register a landbank field",
        CODE,
        "name",
        Arg("--area-ha", float, True),
        Arg("--nitrogen-limit-kg-ha", 250.0),
        Arg("--phosphorus-limit-kg-ha", 80.0),
    ),
    Command(
        "fields", "landbank_fields", "list landbank fields", Arg("--status", specs.FIELD_STATUSES)
    ),
    Command(
        "field-status",
        "landbank_field_status",
        "change field status",
        CODE,
        Arg("status", specs.FIELD_STATUSES),
    ),
    Command(
        "apply",
        "landbank_apply",
        "spread a sludge batch on a field",
        CODE,
        Arg("--field", True),
        Arg("--batch", True),
        Arg("--on-date", True),
        Arg("--dry-tonnes", float),
        Arg("--nitrogen-pct", 4.0),
        Arg("--phosphorus-pct", 2.0),
    ),
    Command("applications", "landbank_applications", "list field applications", "--field"),
    Command("summary", "landbank_summary", "rolling nutrient loading and headroom", AS_OF),
)

_SCREENINGS = CommandGroup(
    "screenings",
    "screenings, grit and scum loads",
    Command(
        "record",
        "screenings_record",
        "log a screenings or grit load",
        CODE,
        PLANT_REQUIRED,
        Arg("--kind", specs.SCREENINGS_KINDS, True),
        Arg("--on-date", True),
        Arg("--wet-tonnes", float, True),
        Arg("--washed", bool),
        Arg("--destination", ""),
        "--cost",
    ),
    Command(
        "list",
        "screenings_list",
        "list screenings loads",
        PLANT,
        Arg("--kind", specs.SCREENINGS_KINDS),
        SINCE,
        UNTIL,
    ),
    Command(
        "summary",
        "screenings_summary",
        "mass per megalitre and disposal cost",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command("trend", "screenings_trend", "monthly screenings mass by kind", PLANT_REQUIRED),
)

_SEPTAGE = CommandGroup(
    "septage",
    "septage receiving",
    Command(
        "receive",
        "septage_receive",
        "log a septage load",
        CODE,
        PLANT_REQUIRED,
        Arg("--haulier", True),
        Arg("--source", specs.SEPTAGE_SOURCES, True),
        Arg("--on-date", True),
        Arg("--volume-m3", float, True),
        Arg("--bod-mg-l", float),
        "--charge",
    ),
    Command("list", "septage_list", "list septage loads", PLANT, "--haulier", SINCE, UNTIL),
    Command(
        "summary",
        "septage_summary",
        "received load, revenue and peak day",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)


def register_logistics(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _PURCHASE_ORDER)
    register_group(leaf, group, _TANKER)
    register_group(leaf, group, _LANDBANK)
    register_group(leaf, group, _SCREENINGS)
    register_group(leaf, group, _SEPTAGE)
