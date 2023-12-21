"""CLI handlers for analytical commands (storms, control, forecasts).

Thin like every handler module: unpack, call one domain function,
decide the exit code. A storm that spilled, or a season with
dry-weather spills, is a negative answer (exit 1), not an error.
Most handlers are one ``call``/``call_negative`` registry entry;
only handlers with real branching keep a function body.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    aeration,
    carbon,
    chlorination,
    chp,
    dewatering,
    digester,
    hydraulics,
    infiltration,
    loads,
    nutrients,
    recycled,
    spc,
    storm,
    telemetry,
    uv,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if
from settlepoint.store import Store


def spc_chart(store: Store, args: argparse.Namespace) -> Result:
    fn = spc.chart_against_baseline if args.against_baseline else spc.control_chart
    result = fn(store, args.plant, args.point, args.parameter, args.since, args.until)
    return negative_if(result, not result["in_control"])


def _carbon_query(args: argparse.Namespace) -> carbon.CarbonQuery:
    return carbon.CarbonQuery(args.plant, args.since, args.until, args.electricity_factor)


def carbon_report(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.carbon_report(store, _carbon_query(args))
    return negative_if(result, result["partial"])


def carbon_trend(store: Store, args: argparse.Namespace) -> Result:
    result = carbon.monthly_trend(store, _carbon_query(args))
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
    "loads_report": call_negative(
        loads.load_report, "partial", "plant", "parameter", "since", "until"
    ),
    "carbon_report": carbon_report,
    "carbon_trend": carbon_trend,
    "carbon_compare": call_negative(
        carbon.compare_plants, "partial", "since", "until", electricity_factor="electricity_factor"
    ),
    "aeration_check": call_negative(
        aeration.aeration_check,
        lambda r: r["partial"] or bool(r["recommendations"]),
        "plant",
        "since",
        "until",
        target_low_mg_l="target_low_mg_l",
        target_high_mg_l="target_high_mg_l",
        aeration_share_pct="aeration_share_pct",
    ),
    "uv_record": call(
        uv.record_reading,
        "actor",
        "plant",
        "on_date",
        "flow_m3d",
        "uvt_pct",
        "dose_mj_cm2",
        "lamps_on",
        "lamps_total",
        lamp_power_kw="lamp_power_kw",
    ),
    "uv_readings": call(uv.list_readings, "plant", "since", "until"),
    "uv_summary": call_negative(
        uv.uv_summary,
        lambda r: r["partial"] or bool(r["failing_days"]),
        "plant",
        "since",
        "until",
        target_dose_mj_cm2="target_dose_mj_cm2",
        min_uvt_pct="min_uvt_pct",
    ),
    "infiltration_report": call_negative(
        infiltration.infiltration_report,
        lambda r: r["partial"] or r["high_rainfall_response"],
        "plant",
        "since",
        "until",
    ),
    "infiltration_compare": call_negative(
        infiltration.compare_plants,
        lambda r: r["partial"] or bool(r["high_response_plants"]),
        "since",
        "until",
    ),
    "digester_record": call_negative(
        digester.record_reading,
        lambda r: not r["stable"],
        "actor",
        "plant",
        "on_date",
        "feed_vs_kg",
        "gas_m3",
        "methane_pct",
        "temperature_c",
        volatile_acids_mg_l="volatile_acids_mg_l",
        alkalinity_mg_l="alkalinity_mg_l",
    ),
    "digester_readings": call(digester.list_readings, "plant", "since", "until"),
    "digester_summary": call_negative(
        digester.digester_summary,
        lambda r: r["partial"] or bool(r["unstable_days"]),
        "plant",
        "since",
        "until",
    ),
    "digester_trend": call_negative(digester.digester_trend, "partial", "plant"),
    "recycled_record": call(
        recycled.record_day,
        "actor",
        "plant",
        "on_date",
        "produced_m3",
        used_process_m3="used_process_m3",
        used_irrigation_m3="used_irrigation_m3",
        used_other_m3="used_other_m3",
    ),
    "recycled_days": call(recycled.list_days, "plant", "since", "until"),
    "recycled_summary": call_negative(
        recycled.recycled_summary, "partial", "plant", "since", "until"
    ),
    "recycled_trend": call_negative(recycled.recycled_trend, "partial", "plant"),
    "recycled_compare": call_negative(recycled.compare_plants, "partial", "since", "until"),
    "sensor_add": call(
        telemetry.create_sensor,
        "actor",
        "code",
        "plant",
        "name",
        "parameter",
        "unit",
        low_threshold="low_threshold",
        high_threshold="high_threshold",
    ),
    "sensor_list": call(telemetry.list_sensors, "plant", "status"),
    "sensor_record": call_negative(
        telemetry.record_reading,
        lambda r: r["breach"] is not None,
        "actor",
        "code",
        "recorded_at",
        "value",
        "quality",
    ),
    "sensor_evaluate": call_negative(
        telemetry.sensor_evaluation,
        lambda r: r["breaches"] > 0 or r["partial"],
        "code",
        "since",
        "until",
    ),
    "chlorination_record": call_negative(
        chlorination.record_reading,
        lambda r: not r["compliant"],
        "actor",
        "plant",
        "on_date",
        "dose_mg_l",
        "residual_mg_l",
        "contact_minutes",
        "flow_m3d",
        temperature_c="temperature_c",
        ph="ph",
        dechlor_residual_mg_l="dechlor_residual_mg_l",
    ),
    "chlorination_readings": call(chlorination.list_readings, "plant", "since", "until"),
    "chlorination_summary": call_negative(
        chlorination.chlorination_summary,
        lambda r: r["partial"] or bool(r["ct_shortfall_days"] or r["dechlor_breach_days"]),
        "plant",
        "since",
        "until",
    ),
    "chlorination_trend": call_negative(chlorination.chlorination_trend, "partial", "plant"),
    "chlorination_compare": call_negative(chlorination.compare_plants, "partial", "since", "until"),
    "dewatering_record": call_negative(
        dewatering.record_run,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        "feed_dry_tonnes",
        "cake_dry_tonnes",
        "cake_solids_pct",
        "run_hours",
        polymer_kg="polymer_kg",
        filtrate_solids_mg_l="filtrate_solids_mg_l",
    ),
    "dewatering_runs": call(dewatering.list_runs, "plant", "since", "until"),
    "dewatering_summary": call_negative(
        dewatering.dewatering_summary,
        lambda r: r["partial"] or bool(r["capture_shortfall_days"] or r["polymer_excess_days"]),
        "plant",
        "since",
        "until",
    ),
    "dewatering_trend": call_negative(dewatering.dewatering_trend, "partial", "plant"),
    "dewatering_compare": call_negative(dewatering.compare_plants, "partial", "since", "until"),
    "chp_record": call_negative(
        chp.record_run,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        "gas_m3",
        "methane_pct",
        "electricity_kwh",
        "run_hours",
        heat_kwh="heat_kwh",
        flare_m3="flare_m3",
    ),
    "chp_runs": call(chp.list_runs, "plant", "since", "until"),
    "chp_summary": call_negative(
        chp.chp_summary,
        lambda r: r["partial"] or bool(r["low_efficiency_days"] or r["high_flare_days"]),
        "plant",
        "since",
        "until",
    ),
    "chp_trend": call_negative(chp.chp_trend, "partial", "plant"),
    "chp_compare": call_negative(chp.compare_plants, "partial", "since", "until"),
    "nutrients_target_set": call(
        nutrients.set_target,
        "actor",
        "code",
        "plant",
        "effective_from",
        "tn_limit_mg_l",
        "tp_limit_mg_l",
        "ammonia_limit_mg_l",
        note="note",
    ),
    "nutrients_targets": call(nutrients.list_targets, "plant"),
    "nutrients_record": call_negative(
        nutrients.record_reading,
        lambda r: not r["compliant"],
        "actor",
        "plant",
        "on_date",
        "flow_m3d",
        "influent_tn_mg_l",
        "effluent_tn_mg_l",
        "influent_ammonia_mg_l",
        "effluent_ammonia_mg_l",
        "influent_tp_mg_l",
        "effluent_tp_mg_l",
        influent_cod_mg_l="influent_cod_mg_l",
        temperature_c="temperature_c",
        anoxic_do_mg_l="anoxic_do_mg_l",
        aerobic_do_mg_l="aerobic_do_mg_l",
        internal_recycle_ratio="internal_recycle_ratio",
        carbon_dose_kg="carbon_dose_kg",
        ferric_dose_kg="ferric_dose_kg",
        alkalinity_mg_l="alkalinity_mg_l",
    ),
    "nutrients_readings": call(nutrients.list_readings, "plant", "since", "until"),
    "nutrients_summary": call_negative(
        nutrients.nutrient_summary,
        lambda r: r["partial"] or bool(r["tn_breach_days"] or r["tp_breach_days"]),
        "plant",
        "since",
        "until",
    ),
    "nutrients_trend": call_negative(nutrients.nutrient_trend, "partial", "plant"),
    "nutrients_compare": call_negative(nutrients.compare_plants, "partial", "since", "until"),
    "nutrients_dosing_plan": call(
        lambda _store, **kw: nutrients.dosing_plan(**kw),
        flow_m3d="flow_m3d",
        influent_tn_mg_l="influent_tn_mg_l",
        target_tn_mg_l="target_tn_mg_l",
        influent_cod_mg_l="influent_cod_mg_l",
        influent_tp_mg_l="influent_tp_mg_l",
        target_tp_mg_l="target_tp_mg_l",
        alkalinity_mg_l="alkalinity_mg_l",
        ammonia_mg_l="ammonia_mg_l",
    ),
    "nutrients_cold_outlook": call_negative(
        nutrients.cold_weather_outlook, "partial", "plant", "forecast_temperature_c"
    ),
    "telemetry_summary": call_negative(
        telemetry.telemetry_summary,
        lambda r: bool(r["breaching_sensors"] or r["stale_sensors"]),
        "plant",
        "as_of",
        "stale_hours",
    ),
}
