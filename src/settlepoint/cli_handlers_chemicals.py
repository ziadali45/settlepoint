"""CLI handlers for chemical and stock commands.

Chemical, bund, delivery, stock, dosing and forecast handlers
live here, mirroring ``cli_parser_chemicals``.
"""

from __future__ import annotations

import argparse

from settlepoint import bunds, chemicals, deliveries, dosing, forecast, specs
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if, ok
from settlepoint.store import Store


def chemical_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        chemicals.create_chemical(
            store,
            args.actor,
            args.code,
            args.name,
            args.unit,
            reorder_level=args.reorder_level,
            unit_cost_cents=specs.parse_money_cents(args.unit_cost, "unit_cost"),
        )
    )


def bund_inspect(store: Store, args: argparse.Namespace) -> Result:
    result = bunds.record_inspection(
        store,
        args.actor,
        args.code,
        args.chemical,
        args.on_date,
        args.bund_capacity_litres,
        args.largest_container_litres,
        integrity_ok=not args.integrity_failed,
        rainwater_present=args.rainwater_present,
        defects=args.defects,
        interval_days=args.interval_days,
    )
    return negative_if(result, not result["passed"])


def delivery_record(store: Store, args: argparse.Namespace) -> Result:
    result = deliveries.record_delivery(
        store,
        args.actor,
        args.code,
        args.plant,
        args.chemical,
        args.supplier,
        args.on_date,
        args.quantity,
        args.concentration_pct,
        args.spec_min_pct,
        args.spec_max_pct,
        receive_into_stock=not args.no_stock,
    )
    return negative_if(result, not result["accepted"])


CHEMICAL_HANDLERS: dict[str, Handler] = {
    "chemical_add": chemical_add,
    "chemical_list": call(chemicals.list_chemicals),
    "bund_inspect": bund_inspect,
    "bund_inspections": call(bunds.list_inspections, "chemical"),
    "bund_summary": call_negative(
        bunds.bund_summary, lambda r: r["partial"] or bool(r["failed"] or r["overdue"]), "as_of"
    ),
    "delivery_record": delivery_record,
    "delivery_list": call(
        deliveries.list_deliveries, "chemical", "supplier", rejected_only="rejected_only"
    ),
    "delivery_summary": call_negative(
        deliveries.delivery_summary,
        lambda r: r["partial"] or r["rejected"] > 0,
        "chemical",
        "since",
        "until",
    ),
    "stock_receive": call(
        chemicals.receive_stock, "actor", "plant", "chemical", "quantity", "note"
    ),
    "stock_dose": call(chemicals.dose_chemical, "actor", "plant", "chemical", "quantity", "note"),
    "stock_adjust": call(
        chemicals.adjust_stock, "actor", "plant", "chemical", "delta", "reason", "note"
    ),
    "stock_list": call(chemicals.list_stock, "plant"),
    "stock_reorder": call_negative(chemicals.reorder_alerts, bool, "plant"),
    "stock_movements": call(chemicals.list_movements, "plant", "limit"),
    "dosing_target": call(
        dosing.set_dosing_target, "actor", "plant", "chemical", "target_mg_per_l", "tolerance_pct"
    ),
    "dosing_check": call_negative(
        dosing.dosing_check,
        lambda r: bool(r["breach_days"] or r["unassessed_days"]),
        "plant",
        "chemical",
        "since",
        "until",
    ),
    "stock_forecast": call_negative(
        forecast.chemical_forecast,
        lambda r: r["reorder_now"] or r["partial"],
        "plant",
        "chemical",
        window_days="window_days",
        horizon_days="horizon_days",
        safety_pct="safety_pct",
        lead_time_days="lead_time_days",
    ),
    "stock_forecast_all": call_negative(
        forecast.plant_forecast,
        lambda r: bool(r["urgent"] or r["unforecastable"]),
        "plant",
        window_days="window_days",
        horizon_days="horizon_days",
    ),
}
