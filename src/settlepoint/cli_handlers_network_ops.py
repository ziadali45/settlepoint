"""Handlers for sewer flushing and standby fuel commands.

Each row maps a handler name to (domain function, negative
predicate or payload key or None, space-separated positional
argument names, keyword argument names). Negative answers
exit 1; see ``cli_support``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from settlepoint import (
    flushing,
    flushing_programme,
    flushing_reports,
    fuel,
    fuel_autonomy,
    fuel_reports,
    fuel_resilience,
)
from settlepoint.cli_support import Handler, call, call_negative

_Spec = tuple[Callable[..., Any], "str | Callable[[Any], bool] | None", str, dict[str, str]]

_SPECS: dict[str, _Spec] = {
    "flushing_route_add": (
        flushing.create_route,
        None,
        "actor code catchment name interval_days target_velocity_m_s crew_size",
        {"criticality": "criticality"},
    ),
    "flushing_routes": (flushing.list_routes, None, "catchment status", {}),
    "flushing_route_show": (flushing.get_route, None, "code", {}),
    "flushing_route_status": (flushing.set_route_status, None, "actor code status", {}),
    "flushing_segment_add": (flushing.add_segment, None, "actor code route pipe sequence_no", {}),
    "flushing_segments": (flushing.route_segments, None, "route", {}),
    "flushing_sediment_add": (
        flushing.record_sediment,
        lambda r: bool(r["problems"]),
        "actor code pipe on_date depth_mm grade method",
        {"note": "note"},
    ),
    "flushing_sediment": (flushing.list_sediment, None, "pipe since until", {}),
    "flushing_risk": (
        flushing_programme.route_risk,
        lambda r: r["partial"] or r["band"] in {"high", "severe"},
        "code as_of",
        {},
    ),
    "flushing_schedule": (
        flushing_programme.flushing_schedule,
        lambda r: r["partial"] or bool(r["overdue"]),
        "catchment as_of",
        {},
    ),
    "flushing_due": (
        flushing_programme.flushing_due,
        lambda r: r["partial"] or bool(r["overdue"]),
        "catchment within_days as_of",
        {},
    ),
    "flushing_budget": (
        flushing_programme.flushing_budget,
        "partial",
        "horizon_days water_cost_cents_per_m3 crew_cost_cents_per_hour catchment as_of",
        {},
    ),
    "flushing_event_add": (
        flushing_reports.record_event,
        lambda r: bool(r["problems"]),
        "actor code route on_date water_m3 duration_min velocity_m_s sediment_removed_kg "
        "sediment_before_mm sediment_after_mm crew_hours cost_cents",
        {"note": "note"},
    ),
    "flushing_events": (flushing_reports.list_events, None, "route catchment since until", {}),
    "flushing_effectiveness": (
        flushing_reports.flushing_effectiveness,
        "partial",
        "code since until",
        {},
    ),
    "flushing_summary": (
        flushing_reports.flushing_summary,
        lambda r: r["partial"] or bool(r["overdue_routes"]),
        "catchment since until as_of",
        {},
    ),
    "flushing_trend": (flushing_reports.flushing_trend, "partial", "catchment", {}),
    "flushing_compare": (flushing_reports.flushing_compare, "partial", "since until", {}),
    "fuel_tank_add": (
        fuel.create_tank,
        None,
        "actor code plant name kind capacity_litres reserve_litres reorder_litres "
        "burn_litres_per_hour rated_load_kw",
        {"asset_code": "asset", "unit_cost_cents_per_litre": "unit_cost_cents_per_litre"},
    ),
    "fuel_tanks": (fuel.list_tanks, None, "plant status", {}),
    "fuel_tank_show": (fuel.get_tank, None, "code", {}),
    "fuel_tank_status": (fuel.set_tank_status, None, "actor code status", {}),
    "fuel_reading_add": (
        fuel.record_reading,
        lambda r: bool(r["problems"]),
        "actor code tank on_date level_litres",
        {"note": "note"},
    ),
    "fuel_readings": (fuel.list_readings, None, "tank since until", {}),
    "fuel_delivery_add": (
        fuel.record_delivery,
        lambda r: bool(r["problems"]),
        "actor code tank on_date invoiced_litres dipped_before_litres dipped_after_litres "
        "unit_cost_cents_per_litre",
        {"supplier": "supplier", "note": "note"},
    ),
    "fuel_deliveries": (fuel.list_deliveries, None, "tank since until", {}),
    "fuel_consumption_add": (
        fuel_resilience.record_consumption,
        lambda r: bool(r["problems"]),
        "actor code tank on_date litres",
        {"run_hours": "run_hours", "load_pct": "load_pct", "reason": "reason", "note": "note"},
    ),
    "fuel_consumption": (fuel_resilience.list_consumption, None, "tank since until", {}),
    "fuel_quality_add": (
        fuel_resilience.record_quality,
        lambda r: bool(r["problems"]),
        "actor code tank on_date water_ppm sediment_mg_l",
        {"polished_litres": "polished_litres", "note": "note"},
    ),
    "fuel_quality": (fuel_resilience.list_quality, None, "tank since until", {}),
    "fuel_autonomy": (
        fuel_autonomy.fuel_autonomy,
        lambda r: r["partial"] or not r["meets_target"],
        "code load_pct target_hours as_of",
        {},
    ),
    "fuel_reorder": (
        fuel_reports.fuel_reorder,
        lambda r: r["partial"] or bool(r["reorder"]),
        "plant as_of",
        {},
    ),
    "fuel_summary": (
        fuel_reports.fuel_summary,
        lambda r: r["partial"] or bool(r["tanks_with_problems"]),
        "plant as_of",
        {},
    ),
    "fuel_watchlist": (
        fuel_reports.fuel_watchlist,
        lambda r: r["partial"] or bool(r["watchlist"]),
        "plant as_of",
        {},
    ),
    "fuel_reconciliation": (
        fuel_reports.fuel_reconciliation,
        lambda r: r["partial"] or bool(r["flagged"]),
        "plant since until",
        {},
    ),
    "fuel_trend": (fuel_reports.fuel_trend, "partial", "plant", {}),
}


def _build(specs: dict[str, _Spec]) -> dict[str, Handler]:
    handlers: dict[str, Handler] = {}
    for name, (fn, negative, names, kw_names) in specs.items():
        if negative is None:
            handlers[name] = call(fn, *names.split(), **kw_names)
        else:
            handlers[name] = call_negative(fn, negative, *names.split(), **kw_names)
    return handlers


NETWORK_OPS_HANDLERS: dict[str, Handler] = _build(_SPECS)
