"""Handlers for pump energy and chemical supply commands."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from settlepoint import (
    chem_supply,
    chem_supply_reports,
    chem_supply_risk,
    pump_energy,
    pump_energy_reports,
    pump_optimisation,
)
from settlepoint.cli_support import Handler, call, call_negative


def _report_handlers(
    prefix: str,
    summary_fn: Callable[..., Any],
    trend_fn: Callable[..., Any],
    compare_fn: Callable[..., Any],
    summary_negative: Callable[[Any], bool],
) -> dict[str, Handler]:
    return {
        f"{prefix}_summary": call_negative(summary_fn, summary_negative, "plant", "since", "until"),
        f"{prefix}_trend": call_negative(trend_fn, "partial", "plant"),
        f"{prefix}_compare": call_negative(compare_fn, "partial", "since", "until"),
    }


PUMP_HANDLERS: dict[str, Handler] = {
    "pump_opt_station_add": call(
        pump_energy.create_station,
        "actor",
        "code",
        "plant",
        "name",
        min_flow_m3h="min_flow_m3h",
        max_flow_m3h="max_flow_m3h",
        wet_well_min_m="wet_well_min_m",
        wet_well_max_m="wet_well_max_m",
        max_starts_per_hour="max_starts_per_hour",
        static_head_m="static_head_m",
    ),
    "pump_opt_station_list": call(pump_energy.list_stations, "plant", "status"),
    "pump_opt_station_status": call_negative(
        pump_energy.set_station_status,
        lambda r: r["status"] == "retired",
        "actor",
        "code",
        "status",
    ),
    "pump_opt_duty_add": call(
        pump_energy.create_duty_point,
        "actor",
        "code",
        "station",
        "asset",
        "role",
        "rated_flow_m3h",
        "rated_head_m",
        "rated_power_kw",
        min_speed_pct="min_speed_pct",
        max_speed_pct="max_speed_pct",
    ),
    "pump_opt_duty_list": call(pump_energy.list_duty_points, "station", "role"),
    "pump_opt_curve_add": call(
        pump_energy.add_curve_point,
        "actor",
        "duty",
        "flow_m3h",
        "head_m",
        "efficiency_pct",
        measured_power_kw="measured_power_kw",
    ),
    "pump_opt_curve_list": call(pump_energy.list_curve_points, "duty"),
    "pump_opt_tariff_add": call(
        pump_energy.create_tariff_window,
        "actor",
        "code",
        "station",
        "name",
        "start_hour",
        "end_hour",
        "price_per_kwh",
    ),
    "pump_opt_tariff_list": call(pump_energy.list_tariff_windows, "station"),
    "pump_opt_optimise": call(
        pump_optimisation.run_optimisation,
        "actor",
        "code",
        "station",
        "run_on",
        "target_flow_m3h",
        "target_head_m",
        "hours",
        "wet_well_level_m",
        starts_this_hour="starts_this_hour",
        tariff_code="tariff",
        hour="hour",
    ),
    "pump_opt_runs": call(pump_optimisation.list_runs, "station", "since", "until"),
    **_report_handlers(
        "pump_opt",
        pump_energy_reports.pump_energy_summary,
        pump_energy_reports.pump_energy_trend,
        pump_energy_reports.compare_pump_energy,
        lambda r: bool(r["partial"]),
    ),
}


CHEM_HANDLERS: dict[str, Handler] = {
    "chem_supply_supplier_add": call(
        chem_supply.create_supplier, "actor", "code", "name", "lead_time_days", contact="contact"
    ),
    "chem_supply_supplier_list": call(chem_supply.list_suppliers, "status"),
    "chem_supply_supplier_status": call_negative(
        chem_supply.set_supplier_status,
        lambda r: r["status"] == "retired",
        "actor",
        "code",
        "status",
    ),
    "chem_supply_contract_add": call(
        chem_supply.create_contract,
        "actor",
        "code",
        "plant",
        "chemical",
        "supplier",
        "role",
        "unit_price",
        "starts_on",
        ends_on="ends_on",
        min_order_qty="min_order_qty",
        lead_time_days="lead_time_days",
    ),
    "chem_supply_contract_list": call(
        chem_supply.list_contracts, "plant", "chemical", "status", "role"
    ),
    "chem_supply_contract_status": call_negative(
        chem_supply.set_contract_status,
        lambda r: r["status"] in ("expired", "terminated"),
        "actor",
        "code",
        "status",
    ),
    "chem_supply_delivery_add": call_negative(
        chem_supply.record_delivery,
        lambda r: (
            r["status"] != "pending"
            and (r["status"] in ("rejected", "partial") or not r["on_time"])
        ),
        "actor",
        "code",
        "contract",
        "ordered_on",
        "promised_on",
        "quantity",
        delivered_on="delivered_on",
        accepted_qty="accepted_qty",
    ),
    "chem_supply_delivery_list": call(
        chem_supply.list_deliveries, "contract", "supplier", "status", "since", "until"
    ),
    "chem_supply_cover": call_negative(
        chem_supply_risk.stock_cover,
        lambda r: bool(r["partial"] or r["cover_below_lead_time"]),
        "plant",
        "chemical",
        as_of="as_of",
        window_days="window_days",
    ),
    "chem_supply_reorder": call_negative(
        chem_supply_risk.reorder_point,
        lambda r: bool(r["needs_order"]),
        "plant",
        "chemical",
        as_of="as_of",
        window_days="window_days",
        service_level="service_level",
    ),
    "chem_supply_risk": call_negative(
        chem_supply_risk.shortage_risk,
        lambda r: r["risk_band"] in ("high", "critical") or bool(r["partial"]),
        "plant",
        "chemical",
        as_of="as_of",
        window_days="window_days",
    ),
    "chem_supply_dual_check": call_negative(
        chem_supply_risk.dual_sourcing_check,
        lambda r: not r["dual_sourced"],
        "plant",
        "chemical",
        as_of="as_of",
    ),
    "chem_supply_reliability": call_negative(
        chem_supply.supplier_reliability,
        lambda r: bool(r["partial"]) or (r["on_time_pct"] is not None and r["on_time_pct"] < 95),
        "supplier",
    ),
    **_report_handlers(
        "chem_supply",
        chem_supply_reports.chem_supply_summary,
        chem_supply_reports.chem_supply_trend,
        chem_supply_reports.compare_chem_supply,
        lambda r: bool(r["partial"] or r["at_risk_chemicals"]),
    ),
}

PUMP_CHEM_HANDLERS: dict[str, Handler] = {**PUMP_HANDLERS, **CHEM_HANDLERS}
