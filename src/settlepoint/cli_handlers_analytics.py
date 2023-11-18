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
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.store import Store


def storm_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        storm.create_storm(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.started_at,
            ended_at=args.ended_at,
            rainfall_mm=args.rainfall_mm,
            peak_flow_m3d=args.peak_flow_m3d,
        )
    )


def storm_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(storm.list_storms(store, args.plant, args.status))


def storm_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(storm.get_storm(store, args.code))


def storm_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        storm.transition_storm(
            store,
            args.actor,
            args.code,
            args.status,
            ended_at=args.ended_at,
            rainfall_mm=args.rainfall_mm,
            peak_flow_m3d=args.peak_flow_m3d,
        )
    )


def storm_report(store: Store, args: argparse.Namespace) -> Result:
    result = storm.storm_report(store, args.code)
    return negative_if(result, not result["spill_free"] or result["exceeded_design_flow"])


def storm_season(store: Store, args: argparse.Namespace) -> Result:
    result = storm.storm_season_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["overflows_outside_storms"] > 0)


def spc_chart(store: Store, args: argparse.Namespace) -> Result:
    if args.against_baseline:
        result = spc.chart_against_baseline(
            store, args.plant, args.point, args.parameter, args.since, args.until
        )
    else:
        result = spc.control_chart(
            store, args.plant, args.point, args.parameter, args.since, args.until
        )
    return negative_if(result, not result["in_control"])


def spc_baseline_set(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        spc.set_baseline(
            store, args.actor, args.plant, args.point, args.parameter, args.since, args.until
        )
    )


def spc_baselines(store: Store, args: argparse.Namespace) -> Result:
    return ok(spc.list_baselines(store, args.plant))


def spc_capability(store: Store, args: argparse.Namespace) -> Result:
    result = spc.capability(
        store, args.plant, args.point, args.parameter, args.upper_limit, args.since, args.until
    )
    return negative_if(result, not result["capable"])


def hydraulics_pipe(store: Store, args: argparse.Namespace) -> Result:
    result = hydraulics.pipe_capacity(store, args.code)
    return negative_if(result, result["flat"] or not result["self_cleansing"])


def hydraulics_catchment(store: Store, args: argparse.Namespace) -> Result:
    result = hydraulics.catchment_capacity(store, args.code)
    return negative_if(result, result["surcharged_at_peak_dwf"] or result["partial"])


def hydraulics_headroom(store: Store, args: argparse.Namespace) -> Result:
    result = hydraulics.plant_headroom(
        store,
        args.plant,
        growth_pct_per_year=args.growth_pct_per_year,
        horizon_years=args.horizon_years,
        peak_factor=args.peak_factor,
    )
    return negative_if(
        result, result["already_over_capacity"] or result["years_to_capacity"] is not None
    )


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
    "storm_add": storm_add,
    "storm_list": storm_list,
    "storm_show": storm_show,
    "storm_transition": storm_transition,
    "storm_report": storm_report,
    "storm_season": storm_season,
    "spc_chart": spc_chart,
    "spc_baseline_set": spc_baseline_set,
    "spc_baselines": spc_baselines,
    "spc_capability": spc_capability,
    "hydraulics_pipe": hydraulics_pipe,
    "hydraulics_catchment": hydraulics_catchment,
    "hydraulics_headroom": hydraulics_headroom,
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
