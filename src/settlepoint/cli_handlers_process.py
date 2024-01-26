"""CLI handlers for process-control commands.

Thin like every handler module: unpack, call one domain
function, decide the exit code. A process day outside its
stated limits is a negative answer (exit 1), not an error.
"""

from __future__ import annotations

from settlepoint import flow_meters, fog, lab_sla, membrane, sludge_age, storm_tanks
from settlepoint.cli_support import Handler, call, call_negative

PROCESS_HANDLERS: dict[str, Handler] = {
    "storm_tank_add": call(
        storm_tanks.create_tank,
        "actor",
        "code",
        "plant",
        "name",
        "capacity_m3",
        "max_emptying_rate_m3h",
        surface_area_m2="surface_area_m2",
        empty_within_hours="empty_within_hours",
    ),
    "storm_tank_list": call(storm_tanks.list_tanks, "plant", "status"),
    "storm_tank_show": call(storm_tanks.get_tank, "code"),
    "storm_tank_status": call(storm_tanks.set_status, "actor", "code", "status"),
    "storm_tank_event": call_negative(
        storm_tanks.record_event,
        lambda r: r["kind"] == "spill",
        "actor",
        "code",
        "tank",
        "kind",
        "started_at",
        ended_at="ended_at",
        volume_m3="volume_m3",
        rainfall_mm="rainfall_mm",
        note="note",
    ),
    "storm_tank_events": call(storm_tanks.list_events, "tank", "kind"),
    "storm_tank_summary": call_negative(
        storm_tanks.tank_summary,
        lambda r: r["partial"] or r["spills"] > 0 or r["late_emptyings"] > 0,
        "code",
    ),
    "storm_tank_readiness": call_negative(
        storm_tanks.readiness, lambda r: not r["ready"], "plant", "as_of"
    ),
    "storm_tank_emptying_plan": call_negative(
        storm_tanks.emptying_plan, lambda r: not r["within_deadline"], "code", "available_rate_m3h"
    ),
    "storm_tank_capacity_check": call_negative(
        storm_tanks.storm_capacity_check,
        lambda r: not r["covers_forecast"] or r["partial"],
        "plant",
        "forecast_runoff_m3",
    ),
    "flow_meter_add": call(
        flow_meters.create_meter,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "range_max_m3h",
        location="location",
        accuracy_pct="accuracy_pct",
        calibration_interval_days="calibration_interval_days",
        installed_on="installed_on",
    ),
    "flow_meter_list": call(flow_meters.list_meters, "plant", "status"),
    "flow_meter_show": call(flow_meters.get_meter, "code"),
    "flow_meter_status": call(flow_meters.set_status, "actor", "code", "status"),
    "flow_meter_check": call_negative(
        flow_meters.record_check,
        lambda r: r["result"] == "fail",
        "actor",
        "code",
        "meter",
        "checked_on",
        "reference_m3h",
        "meter_m3h",
        check_kind="check_kind",
        technician="technician",
        note="note",
    ),
    "flow_meter_checks": call(flow_meters.list_checks, "meter", "result"),
    "flow_meter_due": call_negative(
        flow_meters.due_meters, lambda r: r["overdue"] > 0, "plant", "as_of", "within_days"
    ),
    "flow_meter_correction": call_negative(flow_meters.correction_factor, "partial", "code"),
    "flow_meter_drift": call_negative(
        flow_meters.drift_report,
        lambda r: r["partial"] or r.get("already_beyond_accuracy", False),
        "code",
    ),
    "flow_meter_summary": call_negative(
        flow_meters.meter_summary,
        lambda r: r["partial"] or bool(r["suspect"] or r["never_calibrated"]),
        "plant",
    ),
    "flow_meter_corrected_total": call_negative(
        flow_meters.corrected_total, "partial", "code", "recorded_m3", "days"
    ),
    "membrane_add": call(
        membrane.create_train,
        "actor",
        "code",
        "plant",
        "name",
        "membrane_area_m2",
        "design_flux_lmh",
        "max_tmp_kpa",
    ),
    "membrane_list": call(membrane.list_trains, "plant", "status"),
    "membrane_show": call(membrane.get_train, "code"),
    "membrane_status": call(membrane.set_status, "actor", "code", "status"),
    "membrane_record": call_negative(
        membrane.record_reading,
        lambda r: not r["performing"],
        "actor",
        "code",
        "on_date",
        "permeate_m3",
        "feed_m3",
        "tmp_kpa",
        temperature_c="temperature_c",
        run_hours="run_hours",
        turbidity_ntu="turbidity_ntu",
    ),
    "membrane_readings": call(membrane.list_readings, "code", "since", "until"),
    "membrane_clean": call(
        membrane.record_clean,
        "actor",
        "code",
        "train",
        "cleaned_on",
        "clean_kind",
        chemical="chemical",
        permeability_before="permeability_before",
        permeability_after="permeability_after",
        downtime_hours="downtime_hours",
    ),
    "membrane_cleans": call(membrane.list_cleans, "train"),
    "membrane_summary": call_negative(
        membrane.train_summary,
        lambda r: r["partial"] or bool(r["tmp_breach_days"] or r["turbidity_days"]),
        "code",
        "since",
        "until",
    ),
    "membrane_fouling": call_negative(
        membrane.fouling_forecast,
        lambda r: r["partial"] or r.get("already_below_threshold", False),
        "code",
        "clean_threshold",
    ),
    "membrane_compare": call_negative(membrane.compare_trains, "partial", "plant"),
    "membrane_capacity": call_negative(
        membrane.capacity_check,
        lambda r: not r["covers_requirement"] or r["partial"],
        "plant",
        "required_m3d",
    ),
    "fog_trap_add": call(
        fog.create_trap,
        "actor",
        "code",
        "plant",
        "premises",
        "trap_capacity_litres",
        service_interval_days="service_interval_days",
    ),
    "fog_traps": call(fog.list_traps, "plant", "status"),
    "fog_trap_show": call(fog.get_trap, "code"),
    "fog_trap_status": call(fog.set_status, "actor", "code", "status"),
    "fog_inspect": call_negative(
        fog.record_inspection,
        lambda r: r["result"] != "compliant",
        "actor",
        "code",
        "trap",
        "inspected_on",
        "grease_depth_pct",
        inspector="inspector",
        note="note",
    ),
    "fog_inspections": call(fog.list_inspections, "trap", "result"),
    "fog_service": call(
        fog.record_service,
        "actor",
        "code",
        "trap",
        "serviced_on",
        "volume_removed_litres",
        contractor="contractor",
        disposal_route="disposal_route",
        cost="cost",
    ),
    "fog_services": call(fog.list_services, "trap"),
    "fog_due": call_negative(
        fog.due_traps, lambda r: r["overdue"] > 0, "plant", "as_of", "within_days"
    ),
    "fog_fill_rate": call_negative(
        fog.fill_rate, lambda r: r["partial"] or r.get("interval_too_long", False), "code"
    ),
    "fog_summary": call_negative(
        fog.fog_summary, lambda r: r["partial"] or bool(r["blocked"]), "plant"
    ),
    "lab_sla_policy_add": call(
        lab_sla.create_policy,
        "actor",
        "code",
        "plant",
        "name",
        "priority",
        "turnaround_hours",
        "effective_from",
    ),
    "lab_sla_policies": call(lab_sla.list_policies, "plant", "priority"),
    "lab_sla_policy": call_negative(
        lab_sla.policy_in_force, lambda r: r is None, "plant", "priority", "on"
    ),
    "lab_sla_receive": call(
        lab_sla.receive_job,
        "actor",
        "code",
        "plant",
        "sample_ref",
        "parameter",
        "priority",
        "received_at",
    ),
    "lab_sla_start": call(lab_sla.start_job, "actor", "code", "started_at", "analyst"),
    "lab_sla_report": call_negative(lab_sla.report_job, "breach", "actor", "code", "reported_at"),
    "lab_sla_cancel": call(lab_sla.cancel_job, "actor", "code", "cancelled_at"),
    "lab_sla_jobs": call(lab_sla.list_jobs, "plant", "status", "priority", "parameter", "as_of"),
    "lab_sla_show": call(lab_sla.get_job, "code", "as_of"),
    "lab_sla_verdict": call_negative(lab_sla.job_verdict, "breach", "code", "as_of"),
    "lab_sla_summary": call_negative(
        lab_sla.sla_summary, lambda r: r["partial"] or r["breaches"] > 0, "plant", "since", "until"
    ),
    "lab_sla_trend": call_negative(lab_sla.sla_trend, "partial", "plant"),
    "lab_sla_backlog": call_negative(
        lab_sla.backlog, lambda r: r["partial"] or r["overdue"] > 0, "plant", "as_of"
    ),
    "lab_sla_forecast": call_negative(
        lab_sla.breach_forecast, lambda r: bool(r["at_risk"]), "plant", "as_of", "horizon_hours"
    ),
    "lab_sla_compare": call_negative(lab_sla.compare_plants, "partial", "since", "until"),
    "sludge_age_record": call_negative(
        sludge_age.record_reading,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        "basin_volume_m3",
        "mlss_mg_l",
        "waste_flow_m3d",
        "effluent_flow_m3d",
        mlvss_mg_l="mlvss_mg_l",
        waste_solids_mg_l="waste_solids_mg_l",
        effluent_tss_mg_l="effluent_tss_mg_l",
        influent_bod_kg="influent_bod_kg",
        ras_flow_m3d="ras_flow_m3d",
        ras_solids_mg_l="ras_solids_mg_l",
        svi_ml_g="svi_ml_g",
        temperature_c="temperature_c",
    ),
    "sludge_age_readings": call(sludge_age.list_readings, "plant", "since", "until"),
    "sludge_age_summary": call_negative(
        sludge_age.sludge_age_summary,
        lambda r: r["partial"] or bool(r["low_srt_days"] or r["bulking_days"]),
        "plant",
        "since",
        "until",
    ),
    "sludge_age_trend": call_negative(sludge_age.sludge_age_trend, "partial", "plant"),
    "sludge_age_wasting_plan": call_negative(
        sludge_age.wasting_plan, "partial", "plant", "target_srt_days"
    ),
    "sludge_age_compare": call_negative(sludge_age.compare_plants, "partial", "since", "until"),
}
