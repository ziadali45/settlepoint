"""Argument definitions for site-safety commands.

Confined-space entry, legionella, lifting, noise and fire
commands register here; ``cli_parser_admin`` calls each group
at its place in the administration command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def register_entry(leaf: Leaf, group: Group) -> None:
    g = group("entry", "confined-space entry permits")
    cmd = code_leaf(leaf, g, "issue", "entry_issue", "issue a confined-space permit")
    plant_arg(cmd, required=True)
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--work", required=True)
    cmd.add_argument("--entrants", type=int, required=True)
    cmd.add_argument("--attendant", required=True)
    cmd.add_argument("--rescue-plan", required=True)
    cmd.add_argument("--oxygen-pct", type=float, required=True)
    cmd.add_argument("--h2s-ppm", type=float, required=True)
    cmd.add_argument("--lel-pct", type=float, required=True)
    cmd.add_argument("--valid-from", required=True)
    cmd.add_argument("--valid-until", required=True)
    cmd = leaf(g, "list", "entry_list", "list entry permits")
    plant_arg(cmd)
    status_filter(cmd, specs.ENTRY_PERMIT_STATUSES)
    cmd = code_leaf(leaf, g, "close", "entry_close", "close an entry permit")
    cmd.add_argument("--at")
    cmd.add_argument("--note", default="")
    cmd.add_argument("--cancelled", action="store_true")
    cmd = leaf(g, "board", "entry_board", "live and expired-unclosed permits")
    plant_arg(cmd)
    cmd.add_argument("--at")


def register_legionella(leaf: Leaf, group: Group) -> None:
    g = group("legionella", "water outlets and flushing control")
    cmd = code_leaf(leaf, g, "outlet-add", "legionella_outlet_add", "register a water outlet")
    plant_arg(cmd, required=True)
    cmd.add_argument("--location", required=True)
    cmd.add_argument("--kind", required=True, choices=specs.OUTLET_KINDS)
    cmd.add_argument("--flush-interval-days", type=int, default=7)
    cmd = leaf(g, "outlets", "legionella_outlets", "list water outlets")
    plant_arg(cmd)
    status_filter(cmd, specs.OUTLET_STATUSES)
    cmd = code_leaf(leaf, g, "flush", "legionella_flush", "record an outlet flush")
    cmd.add_argument("--outlet", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--temperature-c", type=float)
    cmd.add_argument("--flushed-by", default="")
    cmd = leaf(g, "summary", "legionella_summary", "flushing currency and growth range")
    plant_arg(cmd)
    cmd.add_argument("--as-of")


def register_lifting(leaf: Leaf, group: Group) -> None:
    g = group("lifting", "lifting equipment examinations")
    cmd = code_leaf(leaf, g, "add", "lifting_add", "register lifting equipment")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.LIFTING_KINDS)
    cmd.add_argument("--swl-kg", type=float, required=True)
    cmd.add_argument("--lifts-people", action="store_true")
    cmd = leaf(g, "list", "lifting_list", "list lifting equipment")
    plant_arg(cmd)
    status_filter(cmd, specs.LIFTING_STATUSES)
    cmd = code_leaf(leaf, g, "examine", "lifting_examine", "record a thorough examination")
    cmd.add_argument("--equipment", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--examiner", required=True)
    cmd.add_argument("--result", required=True, choices=specs.EXAMINATION_RESULTS)
    cmd.add_argument("--defects", default="")
    cmd = leaf(g, "summary", "lifting_summary", "examination currency and fitness")
    plant_arg(cmd)
    cmd.add_argument("--as-of")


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
