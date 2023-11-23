"""CLI handlers for analytical commands (storms, control, forecasts).

Thin like every handler module: unpack, call one domain function,
decide the exit code. A storm that spilled, or a season with
dry-weather spills, is a negative answer (exit 1), not an error.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    aeration,
    carbon,
    digester,
    hydraulics,
    infiltration,
    loads,
    recycled,
    spc,
    storm,
    telemetry,
    uv,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if, ok
from settlepoint.store import Store


def spc_chart(store: Store, args: argparse.Namespace) -> Result:
    fn = spc.chart_against_baseline if args.against_baseline else spc.control_chart
    result = fn(store, args.plant, args.point, args.parameter, args.since, args.until)
    return negative_if(result, not result["in_control"])


def sensor_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        telemetry.create_sensor(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.parameter,
            args.unit,
            low_threshold=args.low_threshold,
            high_threshold=args.high_threshold,
        )
    )


def sensor_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(telemetry.list_sensors(store, args.plant, args.status))


def sensor_record(store: Store, args: argparse.Namespace) -> Result:
    result = telemetry.record_reading(
        store, args.actor, args.code, args.recorded_at, args.value, args.quality
    )
    return negative_if(result, result["breach"] is not None)


def sensor_evaluate(store: Store, args: argparse.Namespace) -> Result:
    result = telemetry.sensor_evaluation(store, args.code, args.since, args.until)
    return negative_if(result, result["breaches"] > 0 or result["partial"])


def telemetry_summary(store: Store, args: argparse.Namespace) -> Result:
    result = telemetry.telemetry_summary(store, args.plant, args.as_of, args.stale_hours)
    return negative_if(result, bool(result["breaching_sensors"] or result["stale_sensors"]))


def loads_report(store: Store, args: argparse.Namespace) -> Result:
    result = loads.load_report(store, args.plant, args.parameter, args.since, args.until)
    return negative_if(result, result["partial"])


def _carbon_query(args: argparse.Namespace) -> carbon.CarbonQuery:
    return carbon.CarbonQuery(args.plant, args.since, args.until, args.electricity_factor)


def carbon_report(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.carbon_report(store, _carbon_query(args))
    return negative_if(result, result["partial"])


def carbon_trend(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.monthly_trend(store, _carbon_query(args))
    return negative_if(result, result["partial"])


def carbon_compare(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.compare_plants(
        store, args.since, args.until, electricity_factor=args.electricity_factor
    )
    return negative_if(result, result["partial"])


def aeration_check(store: Store, args: argparse.Namespace) -> Result:
    result = aeration.aeration_check(
        store,
        args.plant,
        args.since,
        args.until,
        target_low_mg_l=args.target_low_mg_l,
        target_high_mg_l=args.target_high_mg_l,
        aeration_share_pct=args.aeration_share_pct,
    )
    return negative_if(result, result["partial"] or bool(result["recommendations"]))


def uv_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        uv.record_reading(
            store,
            args.actor,
            args.plant,
            args.on_date,
            args.flow_m3d,
            args.uvt_pct,
            args.dose_mj_cm2,
            args.lamps_on,
            args.lamps_total,
            lamp_power_kw=args.lamp_power_kw,
        )
    )


def uv_readings(store: Store, args: argparse.Namespace) -> Result:
    return ok(uv.list_readings(store, args.plant, args.since, args.until))


def uv_summary(store: Store, args: argparse.Namespace) -> Result:
    result = uv.uv_summary(
        store,
        args.plant,
        args.since,
        args.until,
        target_dose_mj_cm2=args.target_dose_mj_cm2,
        min_uvt_pct=args.min_uvt_pct,
    )
    return negative_if(result, result["partial"] or bool(result["failing_days"]))


def infiltration_report(store: Store, args: argparse.Namespace) -> Result:
    result = infiltration.infiltration_report(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or result["high_rainfall_response"])


def infiltration_compare(store: Store, args: argparse.Namespace) -> Result:
    result = infiltration.compare_plants(store, args.since, args.until)
    return negative_if(result, result["partial"] or bool(result["high_response_plants"]))


def digester_record(store: Store, args: argparse.Namespace) -> Result:
    result = digester.record_reading(
        store,
        args.actor,
        args.plant,
        args.on_date,
        args.feed_vs_kg,
        args.gas_m3,
        args.methane_pct,
        args.temperature_c,
        volatile_acids_mg_l=args.volatile_acids_mg_l,
        alkalinity_mg_l=args.alkalinity_mg_l,
    )
    return negative_if(result, not result["stable"])


def digester_readings(store: Store, args: argparse.Namespace) -> Result:
    return ok(digester.list_readings(store, args.plant, args.since, args.until))


def digester_summary(store: Store, args: argparse.Namespace) -> Result:
    result = digester.digester_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or bool(result["unstable_days"]))


def digester_trend(store: Store, args: argparse.Namespace) -> Result:
    result = digester.digester_trend(store, args.plant)
    return negative_if(result, result["partial"])


def recycled_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        recycled.record_day(
            store,
            args.actor,
            args.plant,
            args.on_date,
            args.produced_m3,
            used_process_m3=args.used_process_m3,
            used_irrigation_m3=args.used_irrigation_m3,
            used_other_m3=args.used_other_m3,
        )
    )


def recycled_days(store: Store, args: argparse.Namespace) -> Result:
    return ok(recycled.list_days(store, args.plant, args.since, args.until))


def recycled_summary(store: Store, args: argparse.Namespace) -> Result:
    result = recycled.recycled_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"])


def recycled_trend(store: Store, args: argparse.Namespace) -> Result:
    result = recycled.recycled_trend(store, args.plant)
    return negative_if(result, result["partial"])


def recycled_compare(store: Store, args: argparse.Namespace) -> Result:
    result = recycled.compare_plants(store, args.since, args.until)
    return negative_if(result, result["partial"])


ANALYTICS_HANDLERS: dict[str, Handler] = {
    "storm_add": call(
        storm.create_storm,
        "actor",
        "code",
        "plant",
        "name",
        "started_at",
        ended_at="ended_at",
        rainfall_mm="rainfall_mm",
        peak_flow_m3d="peak_flow_m3d",
    ),
    "storm_list": call(storm.list_storms, "plant", "status"),
    "storm_show": call(storm.get_storm, "code"),
    "storm_transition": call(
        storm.transition_storm,
        "actor",
        "code",
        "status",
        ended_at="ended_at",
        rainfall_mm="rainfall_mm",
        peak_flow_m3d="peak_flow_m3d",
    ),
    "storm_report": call_negative(
        storm.storm_report, lambda r: not r["spill_free"] or r["exceeded_design_flow"], "code"
    ),
    "storm_season": call_negative(
        storm.storm_season_summary,
        lambda r: r["overflows_outside_storms"] > 0,
        "plant",
        "since",
        "until",
    ),
    "spc_chart": spc_chart,
    "spc_baseline_set": call(
        spc.set_baseline, "actor", "plant", "point", "parameter", "since", "until"
    ),
    "spc_baselines": call(spc.list_baselines, "plant"),
    "spc_capability": call_negative(
        spc.capability,
        lambda r: not r["capable"],
        "plant",
        "point",
        "parameter",
        "upper_limit",
        "since",
        "until",
    ),
    "hydraulics_pipe": call_negative(
        hydraulics.pipe_capacity, lambda r: r["flat"] or not r["self_cleansing"], "code"
    ),
    "hydraulics_catchment": call_negative(
        hydraulics.catchment_capacity, lambda r: r["surcharged_at_peak_dwf"] or r["partial"], "code"
    ),
    "hydraulics_headroom": call_negative(
        hydraulics.plant_headroom,
        lambda r: r["already_over_capacity"] or r["years_to_capacity"] is not None,
        "plant",
        growth_pct_per_year="growth_pct_per_year",
        horizon_years="horizon_years",
        peak_factor="peak_factor",
    ),
    "loads_report": loads_report,
    "carbon_report": carbon_report,
    "carbon_trend": carbon_trend,
    "carbon_compare": carbon_compare,
    "aeration_check": aeration_check,
    "uv_record": uv_record,
    "uv_readings": uv_readings,
    "uv_summary": uv_summary,
    "infiltration_report": infiltration_report,
    "infiltration_compare": infiltration_compare,
    "digester_record": digester_record,
    "digester_readings": digester_readings,
    "digester_summary": digester_summary,
    "digester_trend": digester_trend,
    "recycled_record": recycled_record,
    "recycled_days": recycled_days,
    "recycled_summary": recycled_summary,
    "recycled_trend": recycled_trend,
    "recycled_compare": recycled_compare,
    "sensor_add": sensor_add,
    "sensor_list": sensor_list,
    "sensor_record": sensor_record,
    "sensor_evaluate": sensor_evaluate,
    "telemetry_summary": telemetry_summary,
}
