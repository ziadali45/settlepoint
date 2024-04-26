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
