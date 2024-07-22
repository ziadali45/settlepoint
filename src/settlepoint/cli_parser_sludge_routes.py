"""Argument definitions for sludge routes and wet weather.

Money arguments are decimal dollars (``--gate-fee 40.00``); the
handlers parse them to exact cents. Batch selection on plan
build repeats ``--batch``; omitting it plans every eligible
batch at the plant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter
from settlepoint.cli_parser_spec import (
    CODE,
    PLANT,
    PLANT_REQUIRED,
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


def register_wet_weather(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("wet-weather", "wet-weather flow management")
    cmd = code_leaf(leaf, g, "profile-set", "wet_weather_profile_set", "set a plant profile")
    plant_arg(cmd, required=True)
    cmd.add_argument("--pass-forward-m3h", type=float, required=True)
    cmd.add_argument("--dry-weather-flow-m3h", type=float, required=True)
    cmd.add_argument("--runoff-coefficient", type=float, required=True)
    cmd.add_argument("--catchment-area-ha", type=float)
    leaf(g, "profiles", "wet_weather_profiles", "list plant profiles")
    code_leaf(leaf, g, "profile-show", "wet_weather_profile_show", "show a plant profile")
    cmd = leaf(g, "assess", "wet_weather_assess", "assess a storm without recording it")
    plant_arg(cmd, required=True)
    cmd.add_argument("--rainfall-mm", type=float, required=True)
    cmd.add_argument("--duration-hours", type=float, required=True)
    cmd.add_argument("--wetness-index", type=float, default=0.5)
    cmd = code_leaf(leaf, g, "forecast-add", "wet_weather_forecast_add", "issue a forecast")
    plant_arg(cmd, required=True)
    cmd.add_argument("--issued-at", required=True)
    cmd.add_argument("--starts-at", required=True)
    cmd.add_argument("--duration-hours", type=float, required=True)
    cmd.add_argument("--rainfall-mm", type=float, required=True)
    cmd.add_argument("--wetness-index", type=float, default=0.5)
    cmd = leaf(g, "forecasts", "wet_weather_forecasts", "list forecasts")
    plant_arg(cmd)
    status_filter(cmd, specs.WET_WEATHER_FORECAST_STATUSES)
    code_leaf(leaf, g, "forecast-show", "wet_weather_forecast_show", "show a forecast")
    cmd = code_leaf(leaf, g, "actual", "wet_weather_actual", "verify a forecast")
    cmd.add_argument("--actual-peak-m3h", type=float, required=True)
    cmd.add_argument("--actual-rainfall-mm", type=float, required=True)
    cmd.add_argument("--observed-at", required=True)
    cmd = leaf(g, "accuracy", "wet_weather_accuracy", "forecast error statistics")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "trend", "wet_weather_trend", "monthly forecast error")
    plant_arg(cmd, required=True)
    leaf(g, "watchlist", "wet_weather_watchlist", "plants ranked by live-forecast risk")
    cmd = leaf(g, "drawdown", "wet_weather_drawdown", "pre-emptive tank drawdown plan")
    plant_arg(cmd, required=True)
    cmd.add_argument("--forecast")
    cmd = leaf(g, "summary", "wet_weather_summary", "forecasts spills and peak flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
