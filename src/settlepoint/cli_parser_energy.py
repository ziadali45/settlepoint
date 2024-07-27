"""Argument definitions for energy and carbon commands.

Carbon, aeration, digester and CHP commands register here;
``cli_parser_analytics`` calls each group at its place in the
overall analytics command order.
"""

from __future__ import annotations

from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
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

CARBON = CommandGroup(
    "carbon",
    "energy and carbon intensity",
    Command(
        "report",
        "carbon_report",
        "emissions per m3 and per kg BOD removed",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
        Arg("--electricity-factor", float),
    ),
    Command(
        "trend",
        "carbon_trend",
        "monthly intensity trend",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
        Arg("--electricity-factor", float),
    ),
    Command(
        "compare",
        "carbon_compare",
        "intensity league table across plants",
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
        Arg("--electricity-factor", float),
    ),
)

AERATION = CommandGroup(
    "aeration",
    "blower and aeration optimisation",
    Command(
        "check",
        "aeration_check",
        "DO band compliance and energy waste",
        PLANT_REQUIRED,
        SINCE,
        UNTIL,
        Arg("--target-low-mg-l", 1.5),
        Arg("--target-high-mg-l", 2.5),
        Arg("--aeration-share-pct", 55.0),
    ),
)

DIGESTER = CommandGroup(
    "digester",
    "anaerobic digester gas and stability",
    Command(
        "record",
        "digester_record",
        "record a daily digester reading",
        PLANT_REQUIRED,
        Arg("--on-date", True),
        Arg("--feed-vs-kg", float, True),
        Arg("--gas-m3", float, True),
        Arg("--methane-pct", float, True),
        Arg("--temperature-c", float, True),
        Arg("--volatile-acids-mg-l", float),
        Arg("--alkalinity-mg-l", float),
    ),
    Command("readings", "digester_readings", "list digester readings", PLANT, SINCE, UNTIL),
    Command(
        "summary",
        "digester_summary",
        "gas yield, energy and unstable days",
        PLANT_REQUIRED,
        SINCE,
        UNTIL,
    ),
    Command("trend", "digester_trend", "monthly specific gas yield", PLANT_REQUIRED),
)

CHP = CommandGroup(
    "chp",
    "biogas CHP engine performance",
    Command(
        "record",
        "chp_record",
        "record a CHP engine day",
        PLANT_REQUIRED,
        Arg("--on-date", True),
        Arg("--gas-m3", float, True),
        Arg("--methane-pct", float, True),
        Arg("--electricity-kwh", float, True),
        Arg("--run-hours", float, True),
        Arg("--heat-kwh", 0.0),
        Arg("--flare-m3", 0.0),
    ),
    Command("runs", "chp_runs", "list CHP engine days", PLANT, SINCE, UNTIL),
    Command(
        "summary", "chp_summary", "efficiency, availability and flare", PLANT_REQUIRED, SINCE, UNTIL
    ),
    Command("trend", "chp_trend", "monthly electrical efficiency trend", PLANT_REQUIRED),
    Command(
        "compare",
        "chp_compare",
        "rank plants by electrical efficiency",
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)


def register_carbon(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CARBON)


def register_aeration(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, AERATION)


def register_digester(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, DIGESTER)


def register_chp(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CHP)
