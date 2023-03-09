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
