"""Argument definitions for sewer-network commands.

Registration only: each leaf names the handler that will run it, and
choice lists come from ``specs`` so the parser and the domain can never
disagree about an enumeration.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf


def register_network(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("catchment", "sewer catchments")
    cmd = leaf(g, "add", "catchment_add", "add a catchment")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--area-ha", type=float, required=True)
    cmd.add_argument("--population-equivalent", type=int, default=0)
    cmd = leaf(g, "list", "catchment_list", "list catchments")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.CATCHMENT_STATUSES)
    cmd = leaf(g, "show", "catchment_show", "show a catchment")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "catchment_status", "change catchment status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.CATCHMENT_STATUSES)

    g = group("manhole", "manholes")
    cmd = leaf(g, "add", "manhole_add", "add a manhole")
    cmd.add_argument("code")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--depth-m", type=float, required=True)
    cmd.add_argument("--cover-level-m", type=float, required=True)
    cmd.add_argument("--invert-level-m", type=float, required=True)
    cmd.add_argument("--location", default="")
    cmd = leaf(g, "list", "manhole_list", "list manholes")
    cmd.add_argument("--catchment")
    cmd.add_argument("--status", choices=specs.MANHOLE_STATUSES)
    cmd = leaf(g, "show", "manhole_show", "show a manhole")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "manhole_status", "change manhole status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.MANHOLE_STATUSES)

    g = group("pipe", "pipe segments")
    cmd = leaf(g, "add", "pipe_add", "add a pipe segment")
    cmd.add_argument("code")
    cmd.add_argument("--upstream", required=True)
    cmd.add_argument("--downstream", required=True)
    cmd.add_argument("--diameter-mm", type=int, required=True)
    cmd.add_argument("--length-m", type=float, required=True)
    cmd.add_argument("--material", required=True, choices=specs.PIPE_MATERIALS)
    cmd.add_argument("--installed-on")
    cmd = leaf(g, "list", "pipe_list", "list pipe segments")
    cmd.add_argument("--catchment")
    cmd.add_argument("--status", choices=specs.PIPE_STATUSES)
    cmd.add_argument("--material", choices=specs.PIPE_MATERIALS)
    cmd = leaf(g, "show", "pipe_show", "show a pipe segment")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "pipe_status", "change pipe status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.PIPE_STATUSES)

    g = group("inspection", "pipe inspections")
    cmd = leaf(g, "add", "inspection_add", "record a pipe inspection")
    cmd.add_argument("code")
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--inspected-on", required=True)
    cmd.add_argument("--method", required=True, choices=specs.INSPECTION_METHODS)
    cmd.add_argument("--condition-grade", type=int, required=True)
    cmd.add_argument("--inspector", required=True)
    cmd.add_argument("--defects", default="")
    cmd.add_argument("--next-due-on")
    cmd = leaf(g, "list", "inspection_list", "list pipe inspections")
    cmd.add_argument("--pipe")
    cmd.add_argument("--min-grade", type=int)
    cmd = leaf(g, "due", "inspection_due", "pipes due for inspection")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "condition", "inspection_condition", "condition summary by grade")
    cmd.add_argument("--catchment")
