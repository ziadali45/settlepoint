"""Argument definitions for site-safety commands.

Confined-space entry, legionella, lifting, noise and fire
commands register here; ``cli_parser_admin`` calls each group
at its place in the administration command order.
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

ENTRY = CommandGroup(
    "entry",
    "confined-space entry permits",
    Command(
        "issue",
        "entry_issue",
        "issue a confined-space permit",
        CODE,
        PLANT_REQUIRED,
        Arg("--location", True),
        Arg("--work", True),
        Arg("--entrants", int, True),
        Arg("--attendant", True),
        Arg("--rescue-plan", True),
        Arg("--oxygen-pct", float, True),
        Arg("--h2s-ppm", float, True),
        Arg("--lel-pct", float, True),
        Arg("--valid-from", True),
        Arg("--valid-until", True),
    ),
    Command(
        "list",
        "entry_list",
        "list entry permits",
        PLANT,
        Arg("--status", specs.ENTRY_PERMIT_STATUSES),
    ),
    Command(
        "close",
        "entry_close",
        "close an entry permit",
        CODE,
        "--at",
        Arg("--note", ""),
        Arg("--cancelled", bool),
    ),
    Command("board", "entry_board", "live and expired-unclosed permits", PLANT, "--at"),
)

LEGIONELLA = CommandGroup(
    "legionella",
    "water outlets and flushing control",
    Command(
        "outlet-add",
        "legionella_outlet_add",
        "register a water outlet",
        CODE,
        PLANT_REQUIRED,
        Arg("--location", True),
        Arg("--kind", specs.OUTLET_KINDS, True),
        Arg("--flush-interval-days", 7),
    ),
    Command(
        "outlets",
        "legionella_outlets",
        "list water outlets",
        PLANT,
        Arg("--status", specs.OUTLET_STATUSES),
    ),
    Command(
        "flush",
        "legionella_flush",
        "record an outlet flush",
        CODE,
        Arg("--outlet", True),
        Arg("--on-date", True),
        Arg("--temperature-c", float),
        Arg("--flushed-by", ""),
    ),
    Command("summary", "legionella_summary", "flushing currency and growth range", PLANT, AS_OF),
)

LIFTING = CommandGroup(
    "lifting",
    "lifting equipment examinations",
    Command(
        "add",
        "lifting_add",
        "register lifting equipment",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", specs.LIFTING_KINDS, True),
        Arg("--swl-kg", float, True),
        Arg("--lifts-people", bool),
    ),
    Command(
        "list",
        "lifting_list",
        "list lifting equipment",
        PLANT,
        Arg("--status", specs.LIFTING_STATUSES),
    ),
    Command(
        "examine",
        "lifting_examine",
        "record a thorough examination",
        CODE,
        Arg("--equipment", True),
        Arg("--on-date", True),
        Arg("--examiner", True),
        Arg("--result", specs.EXAMINATION_RESULTS, True),
        Arg("--defects", ""),
    ),
    Command("summary", "lifting_summary", "examination currency and fitness", PLANT, AS_OF),
)

NOISE = CommandGroup(
    "noise",
    "boundary noise monitoring",
    Command(
        "record",
        "noise_record",
        "record a boundary noise reading",
        CODE,
        PLANT_REQUIRED,
        Arg("--location", True),
        Arg("--on-date", True),
        Arg("--period", specs.NOISE_PERIODS, True),
        Arg("--laeq-db", float, True),
        Arg("--background-db", float),
        Arg("--source", ""),
    ),
    Command(
        "list",
        "noise_list",
        "list noise readings",
        PLANT,
        Arg("--period", specs.NOISE_PERIODS),
        Arg("--exceedances-only", bool),
    ),
    Command(
        "summary",
        "noise_summary",
        "exceedances by period and location",
        PLANT_REQUIRED,
        SINCE,
        UNTIL,
    ),
)

FIRE = CommandGroup(
    "fire",
    "fire alarm call points and weekly tests",
    Command(
        "call-point-add",
        "fire_call_point_add",
        "register a call point",
        CODE,
        PLANT_REQUIRED,
        Arg("--location", True),
        Arg("--zone", True),
    ),
    Command(
        "call-points",
        "fire_call_points",
        "list fire call points",
        PLANT,
        Arg("--status", specs.CALL_POINT_STATUSES),
    ),
    Command(
        "test",
        "fire_test",
        "record a weekly fire test",
        CODE,
        Arg("--call-point", True),
        Arg("--on-date", True),
        Arg("--result", specs.FIRE_TEST_RESULTS, True),
        Arg("--sounder-failed", bool),
        Arg("--note", ""),
    ),
    Command("summary", "fire_summary", "rotation coverage and weekly gap", PLANT, AS_OF),
)


def register_entry(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, ENTRY)


def register_legionella(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, LEGIONELLA)


def register_lifting(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, LIFTING)


def register_noise(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, NOISE)


def register_fire(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, FIRE)
