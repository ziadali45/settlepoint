"""Argument definitions for chemical and stock commands.

Chemical, bund, delivery and stock commands register here;
``cli_parser`` calls each group at its place in the overall
operations command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, plant_arg
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

CHEMICAL = CommandGroup(
    "chemical",
    "treatment chemicals",
    Command(
        "add",
        "chemical_add",
        "add a chemical",
        CODE,
        "name",
        Arg("--unit", True),
        Arg("--reorder-level", 0.0),
        Arg("--unit-cost", "0"),
    ),
    Command("list", "chemical_list", "list chemicals"),
    Command(
        "bund-inspect",
        "bund_inspect",
        "record a bund inspection",
        CODE,
        Arg("--chemical", True),
        Arg("--on-date", True),
        Arg("--bund-capacity-litres", float, True),
        Arg("--largest-container-litres", float, True),
        Arg("--integrity-failed", bool),
        Arg("--rainwater-present", bool),
        Arg("--defects", ""),
        Arg("--interval-days", 92),
    ),
    Command("bund-inspections", "bund_inspections", "list bund inspections", "--chemical"),
    Command("bund-summary", "bund_summary", "latest bund state per chemical", AS_OF),
    Command(
        "delivery-record",
        "delivery_record",
        "check a chemical delivery",
        CODE,
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("--supplier", True),
        Arg("--on-date", True),
        Arg("--quantity", float, True),
        Arg("--concentration-pct", float, True),
        Arg("--spec-min-pct", float, True),
        Arg("--spec-max-pct", float, True),
        Arg("--no-stock", bool),
    ),
    Command(
        "deliveries",
        "delivery_list",
        "list chemical deliveries",
        "--chemical",
        "--supplier",
        Arg("--rejected-only", bool),
    ),
    Command(
        "delivery-summary",
        "delivery_summary",
        "supplier rejection rates",
        "--chemical",
        SINCE,
        UNTIL,
    ),
)


def register_chemical(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CHEMICAL)


def register_stock(leaf: Leaf, group: Group) -> None:
    g = group("stock", "chemical stock")
    for name, handler, help_text in (
        ("receive", "stock_receive", "receive a delivery"),
        ("dose", "stock_dose", "dose from stock"),
    ):
        cmd = leaf(g, name, handler, help_text)
        plant_arg(cmd, required=True)
        cmd.add_argument("--chemical", required=True)
        cmd.add_argument("quantity", type=float)
        cmd.add_argument("--note", default="")
    cmd = leaf(g, "adjust", "stock_adjust", "adjust stock by a signed delta")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("delta", type=float)
    cmd.add_argument("--reason", required=True, choices=specs.MOVEMENT_REASONS)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "list", "stock_list", "list stock levels")
    plant_arg(cmd)
    cmd = leaf(g, "reorder", "stock_reorder", "stock at or below reorder level")
    plant_arg(cmd)
    cmd = leaf(g, "movements", "stock_movements", "stock movement history")
    plant_arg(cmd)
    cmd.add_argument("--limit", type=int, default=100)
    cmd = leaf(g, "dosing-target", "dosing_target", "set a flow-proportional dosing target")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--target-mg-per-l", type=float, required=True)
    cmd.add_argument("--tolerance-pct", type=float, default=10.0)
    cmd = leaf(g, "dosing-check", "dosing_check", "check dosing against flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "forecast", "stock_forecast", "forecast chemical stock cover")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--window-days", type=int, default=28)
    cmd.add_argument("--horizon-days", type=int, default=30)
    cmd.add_argument("--safety-pct", type=float, default=20.0)
    cmd.add_argument("--lead-time-days", type=int, default=7)
    cmd = leaf(g, "forecast-all", "stock_forecast_all", "forecast all plant chemicals")
    plant_arg(cmd, required=True)
    cmd.add_argument("--window-days", type=int, default=28)
    cmd.add_argument("--horizon-days", type=int, default=30)
