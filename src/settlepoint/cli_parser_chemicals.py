"""Argument definitions for chemical and stock commands.

Chemical, bund, delivery and stock commands register here;
``cli_parser`` calls each group at its place in the overall
operations command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg


def register_chemical(leaf: Leaf, group: Group) -> None:
    g = group("chemical", "treatment chemicals")
    cmd = code_leaf(leaf, g, "add", "chemical_add", "add a chemical")
    cmd.add_argument("name")
    cmd.add_argument("--unit", required=True)
    cmd.add_argument("--reorder-level", type=float, default=0.0)
    cmd.add_argument("--unit-cost", default="0")
    leaf(g, "list", "chemical_list", "list chemicals")
    cmd = code_leaf(leaf, g, "bund-inspect", "bund_inspect", "record a bund inspection")
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--bund-capacity-litres", type=float, required=True)
    cmd.add_argument("--largest-container-litres", type=float, required=True)
    cmd.add_argument("--integrity-failed", action="store_true")
    cmd.add_argument("--rainwater-present", action="store_true")
    cmd.add_argument("--defects", default="")
    cmd.add_argument("--interval-days", type=int, default=92)
    cmd = leaf(g, "bund-inspections", "bund_inspections", "list bund inspections")
    cmd.add_argument("--chemical")
    cmd = leaf(g, "bund-summary", "bund_summary", "latest bund state per chemical")
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "delivery-record", "delivery_record", "check a chemical delivery")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("--supplier", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--quantity", type=float, required=True)
    cmd.add_argument("--concentration-pct", type=float, required=True)
    cmd.add_argument("--spec-min-pct", type=float, required=True)
    cmd.add_argument("--spec-max-pct", type=float, required=True)
    cmd.add_argument("--no-stock", action="store_true")
    cmd = leaf(g, "deliveries", "delivery_list", "list chemical deliveries")
    cmd.add_argument("--chemical")
    cmd.add_argument("--supplier")
    cmd.add_argument("--rejected-only", action="store_true")
    cmd = leaf(g, "delivery-summary", "delivery_summary", "supplier rejection rates")
    cmd.add_argument("--chemical")
    cmd.add_argument("--since")
    cmd.add_argument("--until")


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
