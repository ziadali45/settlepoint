"""Argument definitions for pump energy and chemical supply."""

from __future__ import annotations

from typing import Any

from settlepoint import chem_supply, pump_energy
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def _period_args(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _window_args(cmd: Any) -> None:
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def _report_args(leaf: Leaf, g: Any, prefix: str, summary_help: str, compare_help: str) -> None:
    cmd = leaf(g, "summary", f"{prefix}_summary", summary_help)
    plant_arg(cmd, required=True)
    _period_args(cmd)
    cmd = leaf(g, "trend", f"{prefix}_trend", "monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{prefix}_compare", compare_help)
    _period_args(cmd)


def register_pump_opt(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("pump-opt", "pump-station energy optimisation")
    cmd = code_leaf(leaf, g, "station-add", "pump_opt_station_add", "register a pump station")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--min-flow-m3h", type=float, default=0.0)
    cmd.add_argument("--max-flow-m3h", type=float, required=True)
    cmd.add_argument("--wet-well-min-m", type=float, default=0.0)
    cmd.add_argument("--wet-well-max-m", type=float, required=True)
    cmd.add_argument("--max-starts-per-hour", type=int, default=6)
    cmd.add_argument("--static-head-m", type=float, default=0.0)
    cmd = leaf(g, "station-list", "pump_opt_station_list", "list pump stations")
    plant_arg(cmd)
    status_filter(cmd, pump_energy.STATION_STATUSES)
    cmd = code_leaf(leaf, g, "station-status", "pump_opt_station_status", "change station status")
    status_arg(cmd, pump_energy.STATION_STATUSES)
    cmd = code_leaf(leaf, g, "duty-add", "pump_opt_duty_add", "assign a pump duty point")
    cmd.add_argument("--station", required=True)
    cmd.add_argument("--asset", required=True)
    cmd.add_argument("--role", required=True, choices=pump_energy.DUTY_ROLES)
    cmd.add_argument("--rated-flow-m3h", type=float, required=True)
    cmd.add_argument("--rated-head-m", type=float, required=True)
    cmd.add_argument("--rated-power-kw", type=float, required=True)
    cmd.add_argument("--min-speed-pct", type=float, default=50.0)
    cmd.add_argument("--max-speed-pct", type=float, default=100.0)
    cmd = leaf(g, "duty-list", "pump_opt_duty_list", "list duty points")
    cmd.add_argument("--station")
    cmd.add_argument("--role", choices=pump_energy.DUTY_ROLES)
    cmd = leaf(g, "curve-add", "pump_opt_curve_add", "add an efficiency curve point")
    cmd.add_argument("--duty", required=True)
    cmd.add_argument("--flow-m3h", type=float, required=True)
    cmd.add_argument("--head-m", type=float, required=True)
    cmd.add_argument("--efficiency-pct", type=float, required=True)
    cmd.add_argument("--measured-power-kw", type=float)
    cmd = leaf(g, "curve-list", "pump_opt_curve_list", "list efficiency curve points")
    cmd.add_argument("--duty", required=True)
    cmd = code_leaf(leaf, g, "tariff-add", "pump_opt_tariff_add", "add a tariff window")
    cmd.add_argument("--station", required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--start-hour", type=int, required=True)
    cmd.add_argument("--end-hour", type=int, required=True)
    cmd.add_argument("--price-per-kwh", required=True)
    cmd = leaf(g, "tariff-list", "pump_opt_tariff_list", "list tariff windows")
    cmd.add_argument("--station")
    cmd = code_leaf(leaf, g, "optimise", "pump_opt_optimise", "run duty optimisation")
    cmd.add_argument("--station", required=True)
    cmd.add_argument("--run-on", required=True)
    cmd.add_argument("--target-flow-m3h", type=float, required=True)
    cmd.add_argument("--target-head-m", type=float, required=True)
    cmd.add_argument("--hours", type=float, required=True)
    cmd.add_argument("--wet-well-level-m", type=float, required=True)
    cmd.add_argument("--starts-this-hour", type=int, default=0)
    cmd.add_argument("--tariff")
    cmd.add_argument("--hour", type=int)
    cmd = leaf(g, "runs", "pump_opt_runs", "list optimisation runs")
    cmd.add_argument("--station")
    _window_args(cmd)
    _report_args(
        leaf, g, "pump_opt", "energy and savings summary", "rank plants by specific energy"
    )


def _chem_args(cmd: Any) -> None:
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)


def _as_of_args(cmd: Any, *, window: bool = True) -> None:
    cmd.add_argument("--as-of")
    if window:
        cmd.add_argument("--window-days", type=int, default=30)


def register_chem_supply(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("chem-supply", "chemical supply resilience")
    cmd = code_leaf(leaf, g, "supplier-add", "chem_supply_supplier_add", "register a supplier")
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--lead-time-days", type=float, required=True)
    cmd.add_argument("--contact", default="")
    cmd = leaf(g, "supplier-list", "chem_supply_supplier_list", "list suppliers")
    status_filter(cmd, chem_supply.SUPPLIER_STATUSES)
    cmd = code_leaf(
        leaf, g, "supplier-status", "chem_supply_supplier_status", "change supplier status"
    )
    status_arg(cmd, chem_supply.SUPPLIER_STATUSES)
    cmd = code_leaf(leaf, g, "contract-add", "chem_supply_contract_add", "add a supply contract")
    _chem_args(cmd)
    cmd.add_argument("--supplier", required=True)
    cmd.add_argument("--role", required=True, choices=chem_supply.CONTRACT_ROLES)
    cmd.add_argument("--unit-price", required=True)
    cmd.add_argument("--starts-on", required=True)
    cmd.add_argument("--ends-on")
    cmd.add_argument("--min-order-qty", type=float, default=0.0)
    cmd.add_argument("--lead-time-days", type=float)
    cmd = leaf(g, "contract-list", "chem_supply_contract_list", "list supply contracts")
    plant_arg(cmd)
    cmd.add_argument("--chemical")
    status_filter(cmd, chem_supply.CONTRACT_STATUSES)
    cmd.add_argument("--role", choices=chem_supply.CONTRACT_ROLES)
    cmd = code_leaf(
        leaf, g, "contract-status", "chem_supply_contract_status", "change contract status"
    )
    status_arg(cmd, chem_supply.CONTRACT_STATUSES)
    cmd = code_leaf(leaf, g, "delivery-add", "chem_supply_delivery_add", "record a delivery")
    cmd.add_argument("--contract", required=True)
    cmd.add_argument("--ordered-on", required=True)
    cmd.add_argument("--promised-on", required=True)
    cmd.add_argument("--quantity", type=float, required=True)
    cmd.add_argument("--delivered-on")
    cmd.add_argument("--accepted-qty", type=float)
    cmd = leaf(g, "delivery-list", "chem_supply_delivery_list", "list contracted deliveries")
    cmd.add_argument("--contract")
    cmd.add_argument("--supplier")
    status_filter(cmd, chem_supply.DELIVERY_STATUSES)
    _window_args(cmd)
    cmd = leaf(g, "cover", "chem_supply_cover", "stock cover days")
    _chem_args(cmd)
    _as_of_args(cmd)
    cmd = leaf(g, "reorder", "chem_supply_reorder", "reorder point and safety stock")
    _chem_args(cmd)
    _as_of_args(cmd)
    cmd.add_argument("--service-level", type=int, choices=(90, 95, 99), default=95)
    cmd = leaf(g, "risk", "chem_supply_risk", "shortage risk score")
    _chem_args(cmd)
    _as_of_args(cmd)
    cmd = leaf(g, "dual-check", "chem_supply_dual_check", "dual-sourcing coverage")
    _chem_args(cmd)
    _as_of_args(cmd, window=False)
    cmd = leaf(g, "reliability", "chem_supply_reliability", "supplier reliability")
    cmd.add_argument("--supplier", required=True)
    _report_args(
        leaf, g, "chem_supply", "deliveries, spend and risk", "rank plants by on-time deliveries"
    )
