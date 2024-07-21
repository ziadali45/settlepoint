"""Argument definitions for alarm and odour commands.

Alarm management and odour-complaint commands register here;
``cli_parser`` calls each group at its place in the overall
operations command order.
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
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

ALARM = CommandGroup(
    "alarm",
    "alarm management",
    Command(
        "raise",
        "alarm_raise",
        "raise an alarm",
        CODE,
        PLANT_REQUIRED,
        Arg("--source", True),
        Arg("--severity", specs.ALARM_SEVERITIES, "medium"),
        Arg("--message", ""),
        "--asset",
        "--raised-at",
    ),
    Command(
        "list",
        "alarm_list",
        "list alarms",
        PLANT,
        Arg("--status", specs.ALARM_STATUSES),
        Arg("--severity", specs.ALARM_SEVERITIES),
    ),
    Command("acknowledge", "alarm_acknowledge", "acknowledge an alarm", CODE, "--at"),
    Command(
        "shelve",
        "alarm_shelve",
        "shelve an alarm for a few hours",
        CODE,
        Arg("--hours", float, True),
        "--at",
    ),
    Command("clear", "alarm_clear", "clear an alarm", CODE, "--at"),
    Command("summary", "alarm_summary", "escalations and response times", PLANT, AS_OF),
)

ODOUR = CommandGroup(
    "odour",
    "odour complaints",
    Command(
        "add",
        "odour_add",
        "record an odour complaint",
        CODE,
        PLANT_REQUIRED,
        Arg("--received-at", True),
        Arg("--complainant", ""),
        Arg("--location", ""),
        Arg("--source", specs.ODOUR_SOURCES, "unknown"),
        Arg("--intensity", 3),
        Arg("--wind-direction", ""),
        Arg("--description", ""),
    ),
    Command(
        "list",
        "odour_list",
        "list odour complaints",
        PLANT,
        Arg("--status", specs.ODOUR_STATUSES),
        Arg("--source", specs.ODOUR_SOURCES),
    ),
    Command(
        "transition",
        "odour_transition",
        "move an odour complaint",
        CODE,
        Arg("status", specs.ODOUR_STATUSES),
        "--at",
        Arg("--resolution", ""),
    ),
    Command("summary", "odour_summary", "hotspots and response times", PLANT, SINCE, UNTIL),
)


def register_alarm(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, ALARM)


def register_odour(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, ODOUR)
