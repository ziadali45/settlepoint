"""Argument definitions for site-safety commands.

Confined-space entry, legionella, lifting, noise and fire
commands register here; ``cli_parser_admin`` calls each group
at its place in the administration command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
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


def register_entry(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, ENTRY)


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


def register_legionella(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, LEGIONELLA)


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


def register_lifting(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, LIFTING)


def register_noise(leaf: Leaf, group: Group) -> None:
    g = group("noise", "boundary noise monitoring")
    cmd = code_leaf(leaf, g, "record", "noise_record", "record a boundary noise reading")
    plant_arg(cmd, required=True)
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--period", required=True, choices=specs.NOISE_PERIODS)
    cmd.add_argument("--laeq-db", type=float, required=True)
    cmd.add_argument("--background-db", type=float)
    cmd.add_argument("--source", default="")
    cmd = leaf(g, "list", "noise_list", "list noise readings")
    plant_arg(cmd)
    cmd.add_argument("--period", choices=specs.NOISE_PERIODS)
    cmd.add_argument("--exceedances-only", action="store_true")
    cmd = leaf(g, "summary", "noise_summary", "exceedances by period and location")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def register_fire(leaf: Leaf, group: Group) -> None:
    g = group("fire", "fire alarm call points and weekly tests")
    cmd = code_leaf(leaf, g, "call-point-add", "fire_call_point_add", "register a call point")
    plant_arg(cmd, required=True)
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--zone", required=True)
    cmd = leaf(g, "call-points", "fire_call_points", "list fire call points")
    plant_arg(cmd)
    status_filter(cmd, specs.CALL_POINT_STATUSES)
    cmd = code_leaf(leaf, g, "test", "fire_test", "record a weekly fire test")
    cmd.add_argument("--call-point", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--result", required=True, choices=specs.FIRE_TEST_RESULTS)
    cmd.add_argument("--sounder-failed", action="store_true")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "summary", "fire_summary", "rotation coverage and weekly gap")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
