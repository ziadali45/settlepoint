"""Argument definitions for logistics commands.

Covers chemical purchase orders, tanker scheduling, sludge
landbank fields, screenings loads and septage receiving;
``cli_parser_resources`` registers these groups at their place in
the resource command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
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
