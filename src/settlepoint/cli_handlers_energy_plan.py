"""CLI handlers for CHP dispatch and heat-recovery planning.

Money and tariff strings are parsed exactly here (cents and
milli-cents) before the domain sees them; a plan that leaves
heat unmet, a variance outside tolerance and a heat day with
problems are negative answers (exit 1), not errors.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    dispatch,
    dispatch_outcomes,
    dispatch_plan,
    heat_outlook,
    heat_recovery,
    specs,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if, ok
from settlepoint.store import Store


def dispatch_unit_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        dispatch.create_unit(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.capacity_kw,
            min_load_pct=args.min_load_pct,
            min_run_hours=args.min_run_hours,
            start_cost_cents=specs.parse_money_cents(args.start_cost, "start_cost"),
            heat_ratio=args.heat_ratio,
        )
    )


def dispatch_unit_curve(store: Store, args: argparse.Namespace) -> Result:
    return ok(dispatch.set_curve(store, args.actor, args.code, dispatch.parse_curve(args.points)))


def dispatch_plan_create(store: Store, args: argparse.Namespace) -> Result:
    result = dispatch_plan.create_plan(
        store,
        args.actor,
        args.code,
        args.plant,
        args.on_date,
        args.gas_m3,
        args.methane_pct,
        args.heat_demand_kwh,
        args.site_demand_kwh,
        specs.parse_tariff_millicents(args.import_price, "import_price"),
        specs.parse_tariff_millicents(args.export_price, "export_price"),
        specs.parse_tariff_millicents(args.heat_value, "heat_value"),
        peak_mc=specs.parse_tariff_millicents(args.peak_import_price, "peak_import_price")
        if args.peak_import_price is not None
        else None,
        peak_start=args.peak_start_hour,
        peak_end=args.peak_end_hour,
    )
    return negative_if(result, bool(result["problems"] or result["excluded_units"]))


def dispatch_actual_record(store: Store, args: argparse.Namespace) -> Result:
    result = dispatch_outcomes.record_actual(
        store,
        args.actor,
        args.code,
        args.gas_m3,
        args.electricity_kwh,
        args.heat_kwh,
        args.import_kwh,
        args.export_kwh,
        args.starts,
        start_cost_cents=specs.parse_money_cents(args.start_cost, "start_cost"),
    )
    return negative_if(result, bool(result["problems"]))


ENERGY_PLAN_HANDLERS: dict[str, Handler] = {
    "dispatch_unit_add": dispatch_unit_add,
    "dispatch_unit_curve": dispatch_unit_curve,
    "dispatch_unit_list": call(dispatch.list_units, "plant", "status"),
    "dispatch_unit_show": call(dispatch.get_unit, "code"),
    "dispatch_unit_status": call(dispatch.set_unit_status, "actor", "code", "status"),
    "dispatch_plan": dispatch_plan_create,
    "dispatch_plan_show": call_negative(
        dispatch_plan.get_plan, lambda r: bool(r["problems"]), "code"
    ),
    "dispatch_plan_list": call(dispatch_plan.list_plans, "plant", "since", "until"),
    "dispatch_actual": dispatch_actual_record,
    "dispatch_variance": call_negative(
        dispatch_outcomes.variance, lambda r: bool(r["problems"]), "code"
    ),
    "dispatch_summary": call_negative(
        dispatch_outcomes.dispatch_summary, "partial", "plant", "since", "until"
    ),
    "dispatch_compare": call_negative(
        dispatch_outcomes.compare_plants, "partial", "since", "until"
    ),
    "heat_source_add": call(
        heat_recovery.create_source,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "capacity_kw",
        "recovery_efficiency_pct",
    ),
    "heat_source_list": call(heat_recovery.list_sources, "plant", "status"),
    "heat_source_status": call(heat_recovery.set_source_status, "actor", "code", "status"),
    "heat_sink_add": call(
        heat_recovery.create_sink, "actor", "code", "plant", "name", "kind", "demand_kw", "priority"
    ),
    "heat_sink_list": call(heat_recovery.list_sinks, "plant", "status"),
    "heat_sink_status": call(heat_recovery.set_sink_status, "actor", "code", "status"),
    "heat_record": call_negative(
        heat_recovery.record_day,
        lambda r: bool(r["problems"]),
        "actor",
        "plant",
        "on_date",
        "ambient_temp_c",
        jacket_kwh="jacket_kwh",
        exhaust_kwh="exhaust_kwh",
        effluent_kwh="effluent_kwh",
        sludge_demand_kwh="sludge_demand_kwh",
        building_demand_kwh="building_demand_kwh",
        other_demand_kwh="other_demand_kwh",
        boiler_heat_kwh="boiler_heat_kwh",
        boiler_efficiency_pct="boiler_efficiency_pct",
    ),
    "heat_days": call(heat_recovery.list_days, "plant", "since", "until"),
    "heat_summary": call_negative(heat_outlook.heat_summary, "partial", "plant", "since", "until"),
    "heat_trend": call_negative(heat_outlook.heat_trend, "partial", "plant"),
    "heat_compare": call_negative(heat_outlook.compare_plants, "partial", "since", "until"),
    "heat_capacity": call_negative(
        heat_outlook.capacity, lambda r: not r["covers_demand"], "plant"
    ),
    "heat_cold_snap": call_negative(
        heat_outlook.cold_snap,
        lambda r: r["partial"] or bool(r["boiler_needed_kwh"]),
        "plant",
        "forecast_temp_c",
    ),
}
