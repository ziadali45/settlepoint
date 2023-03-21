"""Argument definitions for plant-resource commands: sludge, energy.

Registration only: each leaf names the handler that will run it, and
choice lists come from ``specs`` so the parser and the domain can never
disagree about an enumeration.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf


def register_resources(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("sludge", "sludge and biosolids batches")
    cmd = leaf(g, "add", "sludge_add", "record a sludge batch")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--produced-on", required=True)
    cmd.add_argument("--wet-tonnes", type=float, required=True)
    cmd.add_argument("--dry-solids-pct", type=float, required=True)
    cmd.add_argument("--unit")
    cmd = leaf(g, "list", "sludge_list", "list sludge batches")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.SLUDGE_STATUSES)
    cmd = leaf(g, "show", "sludge_show", "show a sludge batch")
    cmd.add_argument("code")
    cmd = leaf(g, "transition", "sludge_transition", "move a sludge batch")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.SLUDGE_STATUSES)
    cmd.add_argument("--disposal-route", choices=specs.DISPOSAL_ROUTES)
    cmd.add_argument("--disposed-on")
    cmd.add_argument("--contractor", default="")
    cmd.add_argument("--cost")
    cmd = leaf(g, "summary", "sludge_summary", "sludge production and disposal summary")
    cmd.add_argument("--plant")
    cmd.add_argument("--since")
    cmd.add_argument("--until")

    g = group("energy", "energy meters and consumption")
    cmd = leaf(g, "meter-add", "energy_meter_add", "add an energy meter")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.ENERGY_KINDS)
    cmd.add_argument("--tariff", default="0", help="USD per unit, e.g. 0.125")
    cmd = leaf(g, "meter-list", "energy_meter_list", "list energy meters")
    cmd.add_argument("--plant")
    cmd.add_argument("--kind", choices=specs.ENERGY_KINDS)
    cmd = leaf(g, "record", "energy_record", "record a daily energy reading")
    cmd.add_argument("--meter", required=True)
    cmd.add_argument("date")
    cmd.add_argument("consumption", type=float)
    cmd = leaf(g, "readings", "energy_readings", "list energy readings")
    cmd.add_argument("--meter", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "energy_summary", "energy consumption and intensity summary")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
