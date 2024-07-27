"""Argument definitions for liquid treatment-train commands.

Membrane, clarifier, tertiary filter and primary settlement
commands register here; ``cli_parser_process`` calls each group
at its place in the overall process command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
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

MEMBRANE = CommandGroup(
    "membrane",
    "membrane and tertiary treatment",
    Command(
        "add",
        "membrane_add",
        "add a membrane train",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--membrane-area-m2", float, True),
        Arg("--design-flux-lmh", float, True),
        Arg("--max-tmp-kpa", float, True),
    ),
    Command(
        "list",
        "membrane_list",
        "list membrane trains",
        PLANT,
        Arg("--status", specs.MEMBRANE_TRAIN_STATUSES),
    ),
    Command("show", "membrane_show", "show a membrane train", CODE),
    Command(
        "status",
        "membrane_status",
        "change train status",
        CODE,
        Arg("status", specs.MEMBRANE_TRAIN_STATUSES),
    ),
    Command(
        "record",
        "membrane_record",
        "record a production day",
        CODE,
        Arg("--on-date", True),
        Arg("--permeate-m3", float, True),
        Arg("--feed-m3", float, True),
        Arg("--tmp-kpa", float, True),
        Arg("--temperature-c", 20.0),
        Arg("--run-hours", 24.0),
        Arg("--turbidity-ntu", float),
    ),
    Command("readings", "membrane_readings", "list production days", CODE, SINCE, UNTIL),
    Command(
        "clean",
        "membrane_clean",
        "record a membrane clean",
        CODE,
        "train",
        Arg("--cleaned-on", True),
        "clean_kind",
        Arg("--chemical", ""),
        Arg("--permeability-before", float),
        Arg("--permeability-after", float),
        Arg("--downtime-hours", 0.0),
    ),
    Command("cleans", "membrane_cleans", "list membrane cleans", "--train"),
    Command("summary", "membrane_summary", "production and permeability", CODE, SINCE, UNTIL),
    Command(
        "fouling",
        "membrane_fouling",
        "cleaning threshold projection",
        CODE,
        Arg("--clean-threshold", float, True),
    ),
    Command("compare", "membrane_compare", "rank trains by permeability", PLANT_REQUIRED),
    Command(
        "capacity",
        "membrane_capacity",
        "design capacity vs requirement",
        PLANT_REQUIRED,
        Arg("--required-m3d", float, True),
    ),
)

CLARIFIER = CommandGroup(
    "clarifier",
    "secondary clarifier loading",
    Command(
        "add",
        "clarifier_add",
        "add a clarifier",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--surface-area-m2", float, True),
        Arg("--depth-m", float),
        Arg("--max-sor-m-h", 1.5),
        Arg("--max-solids-loading-kg-m2-h", 6.0),
    ),
    Command("list", "clarifier_list", "list clarifiers", PLANT, "--status"),
    Command("show", "clarifier_show", "show a clarifier", CODE),
    Command("status", "clarifier_status", "change clarifier status", CODE, "status"),
    Command(
        "record",
        "clarifier_record",
        "record a clarifier day",
        CODE,
        Arg("--on-date", True),
        Arg("--flow-m3d", float, True),
        Arg("--mlss-mg-l", float, True),
        Arg("--ras-flow-m3d", 0.0),
        Arg("--blanket-depth-m", float),
        Arg("--effluent-tss-mg-l", float),
        Arg("--scraper-run-hours", float),
    ),
    Command("readings", "clarifier_readings", "list clarifier days", CODE, SINCE, UNTIL),
    Command("summary", "clarifier_summary", "loading and problem days", CODE, SINCE, UNTIL),
    Command(
        "capacity",
        "clarifier_capacity",
        "hydraulic capacity vs peak flow",
        PLANT_REQUIRED,
        Arg("--peak-flow-m3d", float, True),
    ),
)

FILTER = CommandGroup(
    "filter",
    "tertiary filtration",
    Command(
        "add",
        "filter_add",
        "add a tertiary filter",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--media-area-m2", float, True),
        Arg("--kind", "sand"),
        Arg("--max-filtration-rate-m-h", 10.0),
        Arg("--max-headloss-m", 2.5),
        Arg("--target-tss-mg-l", 10.0),
    ),
    Command("list", "filter_list", "list tertiary filters", PLANT, "--status"),
    Command("show", "filter_show", "show a tertiary filter", CODE),
    Command("status", "filter_status", "change filter status", CODE, "status"),
    Command(
        "record",
        "filter_record",
        "record a filter day",
        CODE,
        Arg("--on-date", True),
        Arg("--flow-m3d", float, True),
        Arg("--influent-tss-mg-l", float),
        Arg("--effluent-tss-mg-l", float),
        Arg("--headloss-m", float),
        Arg("--turbidity-ntu", float),
        Arg("--run-hours", float),
    ),
    Command("readings", "filter_readings", "list filter days", CODE, SINCE, UNTIL),
    Command(
        "backwash",
        "filter_backwash",
        "record a backwash",
        CODE,
        "filter",
        Arg("--washed-at", True),
        Arg("--duration-min", float, True),
        Arg("--water-used-m3", float, True),
        Arg("--headloss-before-m", float),
        Arg("--headloss-after-m", float),
    ),
    Command("backwashes", "filter_backwashes", "list backwashes", CODE),
    Command("summary", "filter_summary", "removal and washwater share", CODE, SINCE, UNTIL),
    Command("trend", "filter_trend", "monthly filter performance", CODE),
    Command(
        "capacity",
        "filter_capacity",
        "hydraulic capacity vs peak flow",
        PLANT_REQUIRED,
        Arg("--peak-flow-m3d", float, True),
    ),
)

PRIMARY = CommandGroup(
    "primary",
    "primary settlement tanks",
    Command(
        "add",
        "primary_add",
        "add a primary tank",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--surface-area-m2", float, True),
        Arg("--volume-m3", float),
        Arg("--max-sor-m-h", 2.0),
        Arg("--min-tss-removal-pct", 50.0),
    ),
    Command("list", "primary_list", "list primary tanks", PLANT, "--status"),
    Command("show", "primary_show", "show a primary tank", CODE),
    Command("status", "primary_status", "change tank status", CODE, "status"),
    Command(
        "record",
        "primary_record",
        "record a primary tank day",
        CODE,
        Arg("--on-date", True),
        Arg("--flow-m3d", float, True),
        Arg("--influent-tss-mg-l", float),
        Arg("--effluent-tss-mg-l", float),
        Arg("--influent-bod-mg-l", float),
        Arg("--effluent-bod-mg-l", float),
        Arg("--sludge-withdrawn-m3", 0.0),
        Arg("--sludge-solids-pct", float),
        Arg("--blanket-depth-m", float),
    ),
    Command("readings", "primary_readings", "list primary days", CODE, SINCE, UNTIL),
    Command("summary", "primary_summary", "removal and solids balance", CODE, SINCE, UNTIL),
    Command(
        "capacity",
        "primary_capacity",
        "hydraulic capacity vs peak flow",
        PLANT_REQUIRED,
        Arg("--peak-flow-m3d", float, True),
    ),
)


def register_membrane(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, MEMBRANE)


def register_clarifier(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CLARIFIER)


def register_filter(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, FILTER)


def register_primary(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, PRIMARY)
