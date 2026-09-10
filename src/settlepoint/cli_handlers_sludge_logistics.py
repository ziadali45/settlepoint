"""Handlers for sludge storage, fleet and logistics run commands."""

from __future__ import annotations

import argparse

from settlepoint import (
    sludge_logistics,
    sludge_logistics_reports,
    sludge_logistics_runs,
    sludge_logistics_summary,
    sludge_run_delivery,
    sludge_vehicles,
)
from settlepoint.cli_support import Handler, call, call_negative, money, negative_if
from settlepoint.store import Store

P = "sludge_logistics"


def _freeze(store: Store, args: argparse.Namespace) -> tuple[object, int]:
    result = sludge_run_delivery.transition_run(store, args.actor, args.code, "frozen")
    return negative_if(result, bool(result["partial"]))


def _cancel(store: Store, args: argparse.Namespace) -> tuple[object, int]:
    result = sludge_run_delivery.transition_run(store, args.actor, args.code, "cancelled")
    return negative_if(result, False)


SLUDGE_LOGISTICS_HANDLERS: dict[str, Handler] = {
    f"{P}_storage_add": call(
        sludge_logistics.create_storage,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "capacity_wet_tonnes",
    ),
    f"{P}_storage_list": call(sludge_logistics.list_storage, "plant", "status", "kind"),
    f"{P}_storage_show": call_negative(
        sludge_logistics.get_storage,
        lambda r: r["status"] != "active" or (r["fill_pct"] or 0) >= 85,
        "code",
    ),
    f"{P}_storage_status": call_negative(
        sludge_logistics.set_storage_status,
        lambda r: r["status"] != "active",
        "actor",
        "code",
        "status",
    ),
    f"{P}_level_record": call(
        sludge_logistics.record_level,
        "actor",
        "code",
        "storage",
        "read_on",
        "level_wet_tonnes",
        "source",
    ),
    f"{P}_storage_forecast": call_negative(
        sludge_logistics.storage_forecast,
        lambda r: r["partial"] or (r["days_of_storage"] is not None and r["days_of_storage"] < 7),
        "plant",
        "as_of",
        "lookback_days",
    ),
    f"{P}_vehicle_add": call(
        sludge_vehicles.create_vehicle,
        "actor",
        "code",
        "plant",
        "name",
        "capacity_wet_tonnes",
        "min_dry_solids_pct",
        "max_dry_solids_pct",
        fixed_per_load="fixed_per_load",
        cost_per_km="cost_per_km",
        co2_kg_per_km="co2_kg_per_km",
        max_loads_per_day="max_loads_per_day",
    ),
    f"{P}_vehicle_list": call(sludge_vehicles.list_vehicles, "plant", "status"),
    f"{P}_vehicle_show": call(sludge_vehicles.get_vehicle, "code"),
    f"{P}_vehicle_status": call_negative(
        sludge_vehicles.set_vehicle_status,
        lambda r: r["status"] != "available",
        "actor",
        "code",
        "status",
    ),
    f"{P}_availability_set": call(
        sludge_vehicles.set_availability,
        "actor",
        "code",
        "vehicle",
        "available_on",
        "loads_available",
    ),
    f"{P}_availability_list": call(sludge_vehicles.list_availability, "vehicle", "since", "until"),
    f"{P}_run_create": call(
        sludge_logistics_runs.create_run,
        "actor",
        "code",
        "week_start",
        "objective",
        "plant",
        "carbon_cents_per_kg",
    ),
    f"{P}_run_list": call(sludge_logistics_runs.list_runs, "plant", "status", "week_start"),
    f"{P}_run_show": call_negative(sludge_logistics_runs.get_run, "partial", "code"),
    f"{P}_run_build": call_negative(sludge_logistics_runs.build_run, "partial", "actor", "code"),
    f"{P}_run_freeze": _freeze,
    f"{P}_run_cancel": _cancel,
    f"{P}_delivery_record": call(
        sludge_run_delivery.record_delivery,
        "actor",
        "assignment",
        "actual_wet_tonnes",
        actual_cost_cents=("actual_cost", money("actual_cost")),
        delivered_on="delivered_on",
    ),
    f"{P}_fleet_schedule": call_negative(
        sludge_logistics_reports.fleet_schedule, "partial", "week_start", "vehicle"
    ),
    f"{P}_consolidation": call_negative(
        sludge_logistics_reports.consolidation,
        lambda r: r["partial"] or int(r["low_fill_loads"]) > 0,
        "run",
    ),
    f"{P}_backhaul": call_negative(sludge_logistics_reports.backhaul_scan, "partial", "run"),
    f"{P}_run_compare": call_negative(
        sludge_logistics_reports.compare_runs, "partial", "run", "other"
    ),
    f"{P}_run_variance": call_negative(sludge_logistics_reports.run_variance, "partial", "run"),
    f"{P}_summary": call_negative(
        sludge_logistics_summary.logistics_summary, "partial", "plant", "since", "until"
    ),
    f"{P}_trend": call_negative(sludge_logistics_summary.logistics_trend, "partial", "plant"),
    f"{P}_compare": call_negative(
        sludge_logistics_summary.compare_logistics, "partial", "since", "until"
    ),
    f"{P}_watchlist": call_negative(sludge_logistics_summary.watchlist, "partial", "as_of"),
}
