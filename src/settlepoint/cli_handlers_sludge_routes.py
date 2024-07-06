"""Handlers for sludge route planning and wet-weather commands.

Money crosses the CLI as decimal dollars and is parsed to exact
cents here, at the boundary; the domain only ever sees cents.
Negative answers (infeasible quote, unassigned cake, a forecast
that needs drawdown, partial statistics) exit 1 through
``call_negative``; unusable input raises and exits 2.
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint import (
    sludge_route_delivery,
    sludge_route_plans,
    sludge_routes,
    specs,
    wet_weather,
    wet_weather_reports,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, ok
from settlepoint.store import Store


def _outlet_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        sludge_routes.create_outlet(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.route,
            args.distance_km,
            args.weekly_capacity_wet_tonnes,
            specs.parse_money_cents(args.gate_fee, "gate_fee"),
            specs.parse_money_cents(args.haul_rate, "haul_rate"),
            args.min_dry_solids_pct,
            args.max_dry_solids_pct,
        )
    )


def _plan_transition(status: str) -> Handler:
    def handler(store: Store, args: argparse.Namespace) -> Result:
        return ok(sludge_route_delivery.transition_plan(store, args.actor, args.code, status))

    return handler


def _record_actual(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        sludge_route_delivery.record_actual(
            store,
            args.actor,
            args.code,
            args.actual_wet_tonnes,
            specs.parse_money_cents(args.actual_cost, "actual_cost"),
            args.delivered_on,
        )
    )


def _needs_action(result: dict[str, Any]) -> bool:
    return bool(result["partial"]) or result["recommendation"] != "none"


SLUDGE_ROUTE_HANDLERS: dict[str, Handler] = {
    "sludge_route_outlet_add": _outlet_add,
    "sludge_route_outlets": call(sludge_routes.list_outlets, "plant", "status", "route"),
    "sludge_route_outlet_show": call(sludge_routes.get_outlet, "code"),
    "sludge_route_outlet_status": call(sludge_routes.set_outlet_status, "actor", "code", "status"),
    "sludge_route_quote": call_negative(
        sludge_routes.quote_route, "partial", "batch", "outlet", "wet_tonnes"
    ),
    "sludge_route_alternatives": call_negative(
        sludge_routes.route_alternatives, "partial", "batch"
    ),
    "sludge_route_plan_add": call(
        sludge_route_plans.create_plan, "actor", "code", "plant", "week_start"
    ),
    "sludge_route_plans": call(sludge_route_plans.list_plans, "plant", "status", "week_start"),
    "sludge_route_plan_show": call(sludge_route_plans.get_plan, "code"),
    "sludge_route_plan_build": call_negative(
        sludge_route_plans.build_plan, "partial", "actor", "code", "batch"
    ),
    "sludge_route_plan_confirm": _plan_transition("confirmed"),
    "sludge_route_plan_cancel": _plan_transition("cancelled"),
    "sludge_route_actual": _record_actual,
    "sludge_route_variance": call_negative(sludge_route_delivery.plan_variance, "partial", "code"),
    "sludge_route_schedule": call_negative(
        sludge_route_delivery.weekly_schedule, "partial", "plant", "week_start"
    ),
    "sludge_route_utilisation": call_negative(
        sludge_route_delivery.outlet_utilisation, "partial", "plant", "week_start"
    ),
    "wet_weather_profile_set": call(
        wet_weather.set_profile,
        "actor",
        "code",
        "plant",
        "pass_forward_m3h",
        "dry_weather_flow_m3h",
        "runoff_coefficient",
        "catchment_area_ha",
    ),
    "wet_weather_profiles": call(wet_weather.list_profiles),
    "wet_weather_profile_show": call(wet_weather.get_profile, "code"),
    "wet_weather_assess": call_negative(
        wet_weather.assess, _needs_action, "plant", "rainfall_mm", "duration_hours", "wetness_index"
    ),
    "wet_weather_forecast_add": call_negative(
        wet_weather.issue_forecast,
        lambda result: result["recommendation"] != "none",
        "actor",
        "code",
        "plant",
        "issued_at",
        "starts_at",
        "duration_hours",
        "rainfall_mm",
        "wetness_index",
    ),
    "wet_weather_forecasts": call(wet_weather.list_forecasts, "plant", "status"),
    "wet_weather_forecast_show": call(wet_weather.get_forecast, "code"),
    "wet_weather_actual": call(
        wet_weather.record_actual,
        "actor",
        "code",
        "actual_peak_m3h",
        "actual_rainfall_mm",
        "observed_at",
    ),
    "wet_weather_accuracy": call_negative(
        wet_weather_reports.forecast_accuracy, "partial", "plant", "since", "until"
    ),
    "wet_weather_trend": call_negative(wet_weather_reports.accuracy_trend, "partial", "plant"),
    "wet_weather_watchlist": call_negative(
        wet_weather_reports.readiness_watchlist,
        lambda result: bool(result["partial"]) or result["at_risk"] > 0,
    ),
    "wet_weather_drawdown": call_negative(
        wet_weather_reports.drawdown_plan,
        lambda result: bool(result["partial"]) or result["drawdown_needed_m3"] > 0,
        "plant",
        "forecast",
    ),
    "wet_weather_summary": call_negative(
        wet_weather_reports.plant_summary, "partial", "plant", "since", "until"
    ),
}
