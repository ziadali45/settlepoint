"""CLI handlers for process-control commands.

Thin like every handler module: unpack, call one domain
function, decide the exit code. A process day outside its
stated limits is a negative answer (exit 1), not an error.
"""

from __future__ import annotations

from settlepoint import (
    flow_meters,
    fog,
    grit,
    lab_sla,
    receiving,
    return_liquors,
    storm_tanks,
    training,
)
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
    "training_course_add": call(
        training.create_course,
        "actor",
        "code",
        "name",
        "kind",
        "duration_hours",
        "validity_months",
        provider="provider",
        required_for_role="required_for_role",
    ),
    "training_courses": call(training.list_courses, "kind", "required_for_role"),
    "training_course_show": call(training.get_course, "code"),
    "training_enrol": call(training.enrol, "actor", "code", "course", "operator", "booked_on"),
    "training_enrolments": call(training.list_enrolments, "course", "operator", "status"),
    "training_record": call_negative(
        training.record_attendance,
        lambda r: r["status"] == "failed",
        "actor",
        "code",
        "attended_on",
        "score_pct",
    ),
    "training_cancel": call(training.cancel_enrolment, "actor", "code"),
    "training_matrix": call_negative(
        training.competency_matrix,
        lambda r: r["partial"] or r["gaps"] > 0,
        "plant",
        "role",
        "as_of",
    ),
    "training_expiring": call_negative(
        training.expiring_soon, lambda r: r["expired"] > 0, "within_days", "as_of"
    ),
    "training_summary": call_negative(
        training.training_summary, lambda r: r["partial"] or r["gaps"] > 0, "as_of"
    ),
    "training_transcript": call_negative(
        training.operator_transcript, lambda r: r["gaps"] > 0, "code", "as_of"
    ),
    "training_forecast": call_negative(
        training.training_needs_forecast,
        lambda r: r["partial"] or r["total_seats"] > 0,
        "within_days",
        "as_of",
    ),
    "grit_add": call(grit.create_unit, "actor", "code", "plant", "name", "kind", "design_flow_m3d"),
    "grit_list": call(grit.list_units, "plant", "status"),
    "grit_show": call(grit.get_unit, "code"),
    "grit_status": call(grit.set_status, "actor", "code", "status"),
    "grit_record": call_negative(
        grit.record_reading,
        lambda r: not r["performing"],
        "actor",
        "code",
        "on_date",
        "flow_m3d",
        "grit_captured_kg",
        "volatile_pct",
        washwater_m3="washwater_m3",
        run_hours="run_hours",
    ),
    "grit_readings": call(grit.list_readings, "code", "since", "until"),
    "grit_removal_add": call(
        grit.record_removal,
        "actor",
        "code",
        "unit",
        "removed_on",
        "wet_tonnes",
        disposal_route="disposal_route",
        cost="cost",
    ),
    "grit_removals": call(grit.list_removals, "unit"),
    "grit_summary": call_negative(
        grit.unit_summary,
        lambda r: r["partial"] or bool(r["poorly_washed_days"]),
        "code",
        "since",
        "until",
    ),
    "grit_trend": call_negative(grit.grit_trend, "partial", "code"),
    "grit_compare": call_negative(grit.compare_units, "partial", "plant"),
    "grit_capacity": call_negative(
        grit.capacity_check,
        lambda r: not r["covers_peak"] or r["partial"],
        "plant",
        "peak_flow_m3d",
    ),
    "return_liquors_record": call_negative(
        return_liquors.record_reading,
        lambda r: not r["performing"],
        "actor",
        "plant",
        "on_date",
        centrate_flow_m3d="centrate_flow_m3d",
        centrate_ammonia_mg_l="centrate_ammonia_mg_l",
        supernatant_flow_m3d="supernatant_flow_m3d",
        supernatant_ammonia_mg_l="supernatant_ammonia_mg_l",
        thickener_liquor_flow_m3d="thickener_liquor_flow_m3d",
        thickener_liquor_tss_mg_l="thickener_liquor_tss_mg_l",
        influent_flow_m3d="influent_flow_m3d",
        influent_ammonia_mg_l="influent_ammonia_mg_l",
        balance_tank_level_pct="balance_tank_level_pct",
    ),
    "return_liquors_readings": call(return_liquors.list_readings, "plant", "since", "until"),
    "return_liquors_summary": call_negative(
        return_liquors.return_liquor_summary,
        lambda r: r["partial"] or bool(r["high_share_days"] or r["balance_full_days"]),
        "plant",
        "since",
        "until",
    ),
    "return_liquors_trend": call_negative(return_liquors.return_liquor_trend, "partial", "plant"),
    "return_liquors_plan": call_negative(
        return_liquors.balancing_plan,
        lambda r: r["partial"] or not r["fits_tank"],
        "plant",
        "balance_tank_volume_m3",
        "return_hours",
    ),
    "return_liquors_compare": call_negative(
        return_liquors.compare_plants, "partial", "since", "until"
    ),
    "receiving_add": call(
        receiving.create_site,
        "actor",
        "code",
        "plant",
        "name",
        "watercourse",
        "distance_downstream_m",
    ),
    "receiving_list": call(receiving.list_sites, "plant", "status"),
    "receiving_show": call(receiving.get_site, "code"),
    "receiving_status": call(receiving.set_status, "actor", "code", "status"),
    "receiving_limit_add": call(
        receiving.set_limit,
        "actor",
        "code",
        "site",
        "parameter",
        "limit_value",
        "direction",
        "effective_from",
    ),
    "receiving_limits": call(receiving.list_limits, "site", "parameter"),
    "receiving_record": call_negative(
        receiving.record_reading,
        "exceedance",
        "actor",
        "code",
        "site",
        "sampled_at",
        "parameter",
        "value",
        "unit",
        method="method",
    ),
    "receiving_readings": call(receiving.list_readings, "code", "parameter", "since", "until"),
    "receiving_summary": call_negative(
        receiving.site_summary,
        lambda r: r["partial"] or r["exceedances"] > 0,
        "code",
        "since",
        "until",
    ),
    "receiving_impact": call_negative(
        receiving.impact,
        lambda r: r["partial"] or r["deterioration"],
        "plant",
        "parameter",
        "since",
        "until",
    ),
    "receiving_trend": call_negative(receiving.trend, "partial", "code", "parameter"),
    "receiving_compare": call_negative(
        receiving.compare_sites, "partial", "parameter", "plant", "since", "until"
    ),
}
