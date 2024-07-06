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


def register_digester(leaf: Leaf, group: Group) -> None:
    g = group("digester", "anaerobic digester gas and stability")
    cmd = leaf(g, "record", "digester_record", "record a daily digester reading")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--feed-vs-kg", type=float, required=True)
    cmd.add_argument("--gas-m3", type=float, required=True)
    cmd.add_argument("--methane-pct", type=float, required=True)
    cmd.add_argument("--temperature-c", type=float, required=True)
    cmd.add_argument("--volatile-acids-mg-l", type=float)
    cmd.add_argument("--alkalinity-mg-l", type=float)
    cmd = leaf(g, "readings", "digester_readings", "list digester readings")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "digester_summary", "gas yield, energy and unstable days")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "trend", "digester_trend", "monthly specific gas yield")
    plant_arg(cmd, required=True)


def register_chp(leaf: Leaf, group: Group) -> None:
    g = group("chp", "biogas CHP engine performance")
    cmd = leaf(g, "record", "chp_record", "record a CHP engine day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--gas-m3", type=float, required=True)
    cmd.add_argument("--methane-pct", type=float, required=True)
    cmd.add_argument("--electricity-kwh", type=float, required=True)
    cmd.add_argument("--run-hours", type=float, required=True)
    cmd.add_argument("--heat-kwh", type=float, default=0.0)
    cmd.add_argument("--flare-m3", type=float, default=0.0)
    cmd = leaf(g, "runs", "chp_runs", "list CHP engine days")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "chp_summary", "efficiency, availability and flare")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "trend", "chp_trend", "monthly electrical efficiency trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", "chp_compare", "rank plants by electrical efficiency")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
