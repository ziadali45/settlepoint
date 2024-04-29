"""Argument definitions for energy and carbon commands.

Carbon, aeration, digester and CHP commands register here;
``cli_parser_analytics`` calls each group at its place in the
overall analytics command order.
"""

from __future__ import annotations

from settlepoint.cli_parser_ops import Group, Leaf, plant_arg


def register_carbon(leaf: Leaf, group: Group) -> None:
    g = group("carbon", "energy and carbon intensity")
    cmd = leaf(g, "report", "carbon_report", "emissions per m3 and per kg BOD removed")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--electricity-factor", type=float)
    cmd = leaf(g, "trend", "carbon_trend", "monthly intensity trend")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--electricity-factor", type=float)
    cmd = leaf(g, "compare", "carbon_compare", "intensity league table across plants")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--electricity-factor", type=float)


def register_aeration(leaf: Leaf, group: Group) -> None:
    g = group("aeration", "blower and aeration optimisation")
    cmd = leaf(g, "check", "aeration_check", "DO band compliance and energy waste")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd.add_argument("--target-low-mg-l", type=float, default=1.5)
    cmd.add_argument("--target-high-mg-l", type=float, default=2.5)
    cmd.add_argument("--aeration-share-pct", type=float, default=55.0)
