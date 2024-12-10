"""Handlers for pump energy and chemical supply commands."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from settlepoint import pump_energy, pump_energy_reports, pump_optimisation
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
