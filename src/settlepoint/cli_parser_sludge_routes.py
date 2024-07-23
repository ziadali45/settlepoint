"""Argument definitions for sludge routes and wet weather.

Money arguments are decimal dollars (``--gate-fee 40.00``); the
handlers parse them to exact cents. Batch selection on plan
build repeats ``--batch``; omitting it plans every eligible
batch at the plant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

SLUDGE_ROUTE = CommandGroup(
    "sludge-route",
    "sludge disposal route planning",
    Command(
        "outlet-add",
        "sludge_route_outlet_add",
        "add a disposal outlet",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("route", specs.DISPOSAL_ROUTES),
        Arg("--distance-km", float, True),
        Arg("--weekly-capacity-wet-tonnes", float, True),
        Arg("--gate-fee", str, True, help_text="USD per wet tonne"),
        Arg("--haul-rate", str, True, help_text="USD per tonne-kilometre"),
        Arg("--min-dry-solids-pct", float, True),
        Arg("--max-dry-solids-pct", float, True),
    ),
    Command(
        "outlets",
        "sludge_route_outlets",
        "list disposal outlets",
        PLANT,
        Arg("--status", specs.SLUDGE_OUTLET_STATUSES),
        Arg("--route", specs.DISPOSAL_ROUTES),
    ),
    Command("outlet-show", "sludge_route_outlet_show", "show a disposal outlet", CODE),
    Command(
        "outlet-status",
        "sludge_route_outlet_status",
        "change outlet status",
        CODE,
        Arg("status", specs.SLUDGE_OUTLET_STATUSES),
    ),
    Command(
        "quote",
        "sludge_route_quote",
        "price a batch at an outlet",
        "batch",
        "outlet",
        Arg("--wet-tonnes", float),
    ),
    Command("alternatives", "sludge_route_alternatives", "rank outlets for a batch", "batch"),
    Command(
        "plan-add",
        "sludge_route_plan_add",
        "add a weekly route plan",
        CODE,
        PLANT_REQUIRED,
        Arg("--week-start", str, True, help_text="Monday of the plan week"),
    ),
    Command(
        "plans",
        "sludge_route_plans",
        "list weekly route plans",
        PLANT,
        Arg("--status", specs.SLUDGE_PLAN_STATUSES),
        "--week-start",
    ),
    Command("plan-show", "sludge_route_plan_show", "show a weekly route plan", CODE),
    Command(
        "plan-build",
        "sludge_route_plan_build",
        "assign batches to outlets",
        CODE,
        Arg("--batch", list),
    ),
    Command("plan-confirm", "sludge_route_plan_confirm", "confirm a built plan", CODE),
    Command("plan-cancel", "sludge_route_plan_cancel", "cancel a route plan", CODE),
    Command(
        "actual",
        "sludge_route_actual",
        "record a delivered load",
        CODE,
        Arg("--actual-wet-tonnes", float, True),
        Arg("--actual-cost", str, True, help_text="USD total for the load"),
        Arg("--delivered-on", True),
    ),
    Command("variance", "sludge_route_variance", "planned versus delivered", CODE),
    Command(
        "schedule",
        "sludge_route_schedule",
        "day-by-day loads for a plant-week",
        PLANT_REQUIRED,
        Arg("--week-start", True),
    ),
    Command(
        "utilisation",
        "sludge_route_utilisation",
        "outlet capacity use for a week",
        PLANT_REQUIRED,
        Arg("--week-start", True),
    ),
)


def register_sludge_routes(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, SLUDGE_ROUTE)


WET_WEATHER = CommandGroup(
    "wet-weather",
    "wet-weather flow management",
    Command(
        "profile-set",
        "wet_weather_profile_set",
        "set a plant profile",
        CODE,
        PLANT_REQUIRED,
        Arg("--pass-forward-m3h", float, True),
        Arg("--dry-weather-flow-m3h", float, True),
        Arg("--runoff-coefficient", float, True),
        Arg("--catchment-area-ha", float),
    ),
    Command("profiles", "wet_weather_profiles", "list plant profiles"),
    Command("profile-show", "wet_weather_profile_show", "show a plant profile", CODE),
    Command(
        "assess",
        "wet_weather_assess",
        "assess a storm without recording it",
        PLANT_REQUIRED,
        Arg("--rainfall-mm", float, True),
        Arg("--duration-hours", float, True),
        Arg("--wetness-index", 0.5),
    ),
    Command(
        "forecast-add",
        "wet_weather_forecast_add",
        "issue a forecast",
        CODE,
        PLANT_REQUIRED,
        Arg("--issued-at", True),
        Arg("--starts-at", True),
        Arg("--duration-hours", float, True),
        Arg("--rainfall-mm", float, True),
        Arg("--wetness-index", 0.5),
    ),
    Command(
        "forecasts",
        "wet_weather_forecasts",
        "list forecasts",
        PLANT,
        Arg("--status", specs.WET_WEATHER_FORECAST_STATUSES),
    ),
    Command("forecast-show", "wet_weather_forecast_show", "show a forecast", CODE),
    Command(
        "actual",
        "wet_weather_actual",
        "verify a forecast",
        CODE,
        Arg("--actual-peak-m3h", float, True),
        Arg("--actual-rainfall-mm", float, True),
        Arg("--observed-at", True),
    ),
    Command("accuracy", "wet_weather_accuracy", "forecast error statistics", PLANT, SINCE, UNTIL),
    Command("trend", "wet_weather_trend", "monthly forecast error", PLANT_REQUIRED),
    Command("watchlist", "wet_weather_watchlist", "plants ranked by live-forecast risk"),
    Command(
        "drawdown",
        "wet_weather_drawdown",
        "pre-emptive tank drawdown plan",
        PLANT_REQUIRED,
        "--forecast",
    ),
    Command(
        "summary",
        "wet_weather_summary",
        "forecasts spills and peak flow",
        PLANT_REQUIRED,
        SINCE,
        UNTIL,
    ),
)


def register_wet_weather(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, WET_WEATHER)
