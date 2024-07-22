"""Argument definitions for chemical and stock commands.

Chemical, bund, delivery and stock commands register here;
``cli_parser`` calls each group at its place in the overall
operations command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    SINCE_REQUIRED,
    UNTIL,
    UNTIL_REQUIRED,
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

STOCK = CommandGroup(
    "stock",
    "chemical stock",
    Command(
        "receive",
        "stock_receive",
        "receive a delivery",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("quantity", float),
        Arg("--note", ""),
    ),
    Command(
        "dose",
        "stock_dose",
        "dose from stock",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("quantity", float),
        Arg("--note", ""),
    ),
    Command(
        "adjust",
        "stock_adjust",
        "adjust stock by a signed delta",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("delta", float),
        Arg("--reason", specs.MOVEMENT_REASONS, True),
        Arg("--note", ""),
    ),
    Command("list", "stock_list", "list stock levels", PLANT),
    Command("reorder", "stock_reorder", "stock at or below reorder level", PLANT),
    Command("movements", "stock_movements", "stock movement history", PLANT, Arg("--limit", 100)),
    Command(
        "dosing-target",
        "dosing_target",
        "set a flow-proportional dosing target",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("--target-mg-per-l", float, True),
        Arg("--tolerance-pct", 10.0),
    ),
    Command(
        "dosing-check",
        "dosing_check",
        "check dosing against flow",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "forecast",
        "stock_forecast",
        "forecast chemical stock cover",
        PLANT_REQUIRED,
        Arg("--chemical", True),
        Arg("--window-days", 28),
        Arg("--horizon-days", 30),
        Arg("--safety-pct", 20.0),
        Arg("--lead-time-days", 7),
    ),
    Command(
        "forecast-all",
        "stock_forecast_all",
        "forecast all plant chemicals",
        PLANT_REQUIRED,
        Arg("--window-days", 28),
        Arg("--horizon-days", 30),
    ),
)


def register_chemical(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CHEMICAL)


def register_stock(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, STOCK)
