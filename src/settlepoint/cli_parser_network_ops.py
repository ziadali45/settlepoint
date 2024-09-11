"""Argument definitions for sewer flushing and standby fuel."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg


def _opts(cmd: Any, *flags: str) -> None:
    for flag in flags:
        cmd.add_argument(flag)


def _reqs(cmd: Any, kind: type, *flags: str) -> None:
    for flag in flags:
        cmd.add_argument(flag, type=kind, required=True)


def _dated(cmd: Any) -> None:
    _opts(cmd, "--since", "--until")


def _req_str(cmd: Any, *flags: str) -> None:
    for flag in flags:
        cmd.add_argument(flag, required=True)


def register_network_ops(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("flushing", "sewer flushing programmes")
    cmd = code_leaf(leaf, g, "route-add", "flushing_route_add", "add a flushing route")
    cmd.add_argument("name")
    _req_str(cmd, "--catchment")
    _reqs(cmd, int, "--interval-days", "--crew-size")
    _reqs(cmd, float, "--target-velocity-m-s")
    cmd.add_argument("--criticality", choices=specs.CRITICALITIES, default="medium")
    cmd = leaf(g, "routes", "flushing_routes", "list flushing routes")
    _opts(cmd, "--catchment")
    cmd.add_argument("--status", choices=specs.FLUSH_ROUTE_STATUSES)
    code_leaf(leaf, g, "route-show", "flushing_route_show", "show a flushing route")
    cmd = code_leaf(leaf, g, "route-status", "flushing_route_status", "change route status")
    status_arg(cmd, specs.FLUSH_ROUTE_STATUSES)
    cmd = code_leaf(leaf, g, "segment-add", "flushing_segment_add", "add a pipe to a route")
    _req_str(cmd, "--route", "--pipe")
    _reqs(cmd, int, "--sequence-no")
    cmd = leaf(g, "segments", "flushing_segments", "list route segments in order")
    cmd.add_argument("--route", required=True)
    cmd = code_leaf(leaf, g, "sediment-add", "flushing_sediment_add", "record sediment depth")
    _req_str(cmd, "--pipe", "--on-date")
    _reqs(cmd, float, "--depth-mm")
    _reqs(cmd, int, "--grade")
    cmd.add_argument("--method", required=True, choices=specs.SEDIMENT_METHODS)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "sediment", "flushing_sediment", "list sediment observations")
    _opts(cmd, "--pipe")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "risk", "flushing_risk", "sediment risk for a route")
    _opts(cmd, "--as-of")
    for name, handler, help_text in (
        ("schedule", "flushing_schedule", "active routes by flushing priority"),
        ("due", "flushing_due", "routes never flushed, overdue or due soon"),
    ):
        cmd = leaf(g, name, handler, help_text)
        _opts(cmd, "--catchment", "--as-of")
        if name == "due":
            cmd.add_argument("--within-days", type=int, default=30)
    cmd = leaf(g, "budget", "flushing_budget", "crew and water budget for due routes")
    _reqs(cmd, int, "--horizon-days", "--water-cost-cents-per-m3", "--crew-cost-cents-per-hour")
    _opts(cmd, "--catchment", "--as-of")
    cmd = code_leaf(leaf, g, "event-add", "flushing_event_add", "record a completed flush")
    _req_str(cmd, "--route", "--on-date")
    _reqs(
        cmd,
        float,
        "--water-m3",
        "--duration-min",
        "--velocity-m-s",
        "--sediment-removed-kg",
        "--sediment-before-mm",
        "--sediment-after-mm",
        "--crew-hours",
    )
    _reqs(cmd, int, "--cost-cents")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "events", "flushing_events", "list flush events")
    _opts(cmd, "--route", "--catchment")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "effectiveness", "flushing_effectiveness", "route effectiveness")
    _req_str(cmd, "--since", "--until")
    cmd = leaf(g, "summary", "flushing_summary", "flushing fleet and totals")
    _opts(cmd, "--catchment", "--as-of")
    _dated(cmd)
    cmd = leaf(g, "trend", "flushing_trend", "monthly flushing trend")
    _opts(cmd, "--catchment")
    cmd = leaf(g, "compare", "flushing_compare", "rank catchments by sediment removal")
    _req_str(cmd, "--since", "--until")

    g = group("fuel", "standby fuel management")
    cmd = code_leaf(leaf, g, "tank-add", "fuel_tank_add", "add a standby fuel tank")
    cmd.add_argument("name")
    plant_arg(cmd, required=True)
    cmd.add_argument("--kind", required=True, choices=specs.FUEL_KINDS)
    _reqs(
        cmd,
        float,
        "--capacity-litres",
        "--reserve-litres",
        "--reorder-litres",
        "--burn-litres-per-hour",
        "--rated-load-kw",
    )
    _opts(cmd, "--asset")
    cmd.add_argument("--unit-cost-cents-per-litre", type=int, default=0)
    cmd = leaf(g, "tanks", "fuel_tanks", "list standby fuel tanks")
    plant_arg(cmd)
    cmd.add_argument("--status", choices=specs.FUEL_TANK_STATUSES)
    code_leaf(leaf, g, "tank-show", "fuel_tank_show", "show a fuel tank")
    cmd = code_leaf(leaf, g, "tank-status", "fuel_tank_status", "change tank status")
    status_arg(cmd, specs.FUEL_TANK_STATUSES)
    cmd = code_leaf(leaf, g, "reading-add", "fuel_reading_add", "record a dipped level")
    _req_str(cmd, "--tank", "--on-date")
    _reqs(cmd, float, "--level-litres")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "readings", "fuel_readings", "list fuel level readings")
    _opts(cmd, "--tank")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "delivery-add", "fuel_delivery_add", "record a fuel delivery")
    _req_str(cmd, "--tank", "--on-date")
    _reqs(cmd, float, "--invoiced-litres", "--dipped-before-litres", "--dipped-after-litres")
    _reqs(cmd, int, "--unit-cost-cents-per-litre")
    cmd.add_argument("--supplier", default="")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "deliveries", "fuel_deliveries", "list fuel deliveries")
    _opts(cmd, "--tank")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "consumption-add", "fuel_consumption_add", "record fuel use")
    _req_str(cmd, "--tank", "--on-date")
    _reqs(cmd, float, "--litres")
    cmd.add_argument("--run-hours", type=float, default=0.0)
    cmd.add_argument("--load-pct", type=float, default=0.0)
    cmd.add_argument("--reason", choices=specs.FUEL_CONSUMPTION_REASONS, default="test")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "consumption", "fuel_consumption", "list fuel consumption")
    _opts(cmd, "--tank")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "quality-add", "fuel_quality_add", "record a quality test")
    _req_str(cmd, "--tank", "--on-date")
    _reqs(cmd, float, "--water-ppm", "--sediment-mg-l")
    cmd.add_argument("--polished-litres", type=float, default=0.0)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "quality", "fuel_quality", "list fuel quality tests")
    _opts(cmd, "--tank")
    _dated(cmd)
    cmd = code_leaf(leaf, g, "autonomy", "fuel_autonomy", "runtime autonomy above reserve")
    cmd.add_argument("--load-pct", type=float, default=75.0)
    cmd.add_argument("--target-hours", type=float, default=72.0)
    _opts(cmd, "--as-of")
    for name, handler, help_text in (
        ("reorder", "fuel_reorder", "tanks needing a fuel order"),
        ("summary", "fuel_summary", "fuel fleet and resilience summary"),
        ("watchlist", "fuel_watchlist", "tanks with resilience problems"),
    ):
        cmd = leaf(g, name, handler, help_text)
        plant_arg(cmd)
        _opts(cmd, "--as-of")
    cmd = leaf(g, "reconciliation", "fuel_reconciliation", "book versus dipped totals")
    plant_arg(cmd)
    _dated(cmd)
    cmd = leaf(g, "trend", "fuel_trend", "monthly deliveries and consumption")
    plant_arg(cmd)
