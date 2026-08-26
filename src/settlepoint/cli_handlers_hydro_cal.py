"""Handlers for network hydraulic model calibration commands."""

from __future__ import annotations

from settlepoint import (
    hydro_cal,
    hydro_cal_adjustments,
    hydro_cal_events,
    hydro_cal_metrics,
    hydro_cal_points,
    hydro_cal_recalibrations,
    hydro_cal_reports,
)
from settlepoint.cli_support import Handler, call, call_negative


def _flagged(result: dict[str, object]) -> bool:
    return bool(result["partial"] or result["problems"])


HYDRO_CAL_HANDLERS: dict[str, Handler] = {
    "hydro_cal_model_add": call(
        hydro_cal.create_model,
        "actor",
        "code",
        "catchment",
        model_name="name",
        model_version_label="version_label",
        model_software="software",
        model_roughness_basis="roughness_basis",
        model_base_roughness_n="base_roughness_n",
        model_infiltration_mm_day="infiltration_mm_day",
        model_runoff_coefficient="runoff_coefficient",
        model_built_on="built_on",
        model_recal_interval_days="recal_interval_days",
    ),
    "hydro_cal_model_list": call(hydro_cal.list_models, "catchment", "plant", "status"),
    "hydro_cal_model_show": call(hydro_cal.get_model, "code"),
    "hydro_cal_model_status": call_negative(
        hydro_cal.set_model_status, lambda r: r["status"] != "active", "actor", "code", "status"
    ),
    "hydro_cal_event_add": call(
        hydro_cal_events.create_event,
        "actor",
        "code",
        "model",
        event_kind="kind",
        event_monitor_code="monitor_code",
        event_monitor_kind="monitor_kind",
        event_started_on="started_on",
        event_ended_on="ended_on",
        event_rainfall_mm="rainfall_mm",
        event_antecedent_dry_days="antecedent_dry_days",
    ),
    "hydro_cal_event_list": call(
        hydro_cal_events.list_events, "model", "catchment", "kind", "status", "since", "until"
    ),
    "hydro_cal_event_show": call_negative(
        hydro_cal_events.get_event, lambda r: r["status"] == "voided", "code"
    ),
    "hydro_cal_event_accept": call(hydro_cal_points.accept_event, "actor", "code"),
    "hydro_cal_event_void": call_negative(
        hydro_cal_points.void_event,
        lambda r: r["status"] == "voided",
        "actor",
        "code",
        event_void_reason="reason",
    ),
    "hydro_cal_point_add": call(
        hydro_cal_points.add_point,
        "actor",
        "event",
        point_observed_at="observed_at",
        point_observed_flow_l_s="observed_flow_l_s",
        point_modelled_flow_l_s="modelled_flow_l_s",
        point_observed_depth_m="observed_depth_m",
        point_modelled_depth_m="modelled_depth_m",
        point_quality="quality",
    ),
    "hydro_cal_point_list": call(hydro_cal_points.list_points, "event"),
    "hydro_cal_evaluate": call_negative(
        hydro_cal_metrics.evaluate_event,
        lambda r: r["partial"] or r["grade"] in ("D", "E", "ungraded"),
        "code",
    ),
    "hydro_cal_adjustment_add": call(
        hydro_cal_adjustments.create_adjustment,
        "actor",
        "code",
        "model",
        adjustment_parameter="parameter",
        adjustment_scope="scope",
        adjustment_before_value="before_value",
        adjustment_after_value="after_value",
        adjustment_reason="reason",
        adjustment_effective_on="effective_on",
        adjustment_event_code="event",
        adjustment_scope_ref="scope_ref",
    ),
    "hydro_cal_adjustment_list": call(
        hydro_cal_adjustments.list_adjustments, "model", "parameter", "status"
    ),
    "hydro_cal_adjustment_show": call(hydro_cal_adjustments.get_adjustment, "code"),
    "hydro_cal_adjustment_status": call_negative(
        hydro_cal_adjustments.set_adjustment_status,
        lambda r: r["status"] == "rejected",
        "actor",
        "code",
        "status",
    ),
    "hydro_cal_recalibration_add": call(
        hydro_cal_recalibrations.create_recalibration,
        "actor",
        "code",
        "model",
        recal_due_on="due_on",
        recal_reason="reason",
        recal_owner="owner",
        recal_priority="priority",
    ),
    "hydro_cal_recalibration_list": call(
        hydro_cal_recalibrations.list_recalibrations, "model", "status"
    ),
    "hydro_cal_recalibration_show": call(hydro_cal_recalibrations.get_recalibration, "code"),
    "hydro_cal_recalibration_status": call_negative(
        hydro_cal_recalibrations.set_recalibration_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
        recal_completion_event_code="completion_event",
        recal_completed_on="completed_on",
    ),
    "hydro_cal_confidence": call_negative(
        hydro_cal_reports.model_confidence, _flagged, "code", "as_of"
    ),
    "hydro_cal_catchment_confidence": call_negative(
        hydro_cal_reports.catchment_confidence, _flagged, "code", "as_of"
    ),
    "hydro_cal_monitors": call_negative(
        hydro_cal_reports.monitor_summary,
        lambda r: r["partial"] or any(m["grade"] in ("D", "E", "ungraded") for m in r["monitors"]),
        "model",
    ),
    "hydro_cal_due": call_negative(
        hydro_cal_reports.due_models, lambda r: int(r["count"]) > 0, "plant", "as_of", "within_days"
    ),
    "hydro_cal_watchlist": call_negative(
        hydro_cal_reports.watchlist, lambda r: int(r["count"]) > 0, "as_of"
    ),
    "hydro_cal_summary": call_negative(
        hydro_cal_reports.hydro_cal_summary,
        lambda r: r["partial"] or r["models_with_problems"] or r["recalibration_overdue"],
        "plant",
        "as_of",
    ),
    "hydro_cal_compare": call_negative(hydro_cal_reports.compare_models, "partial", "as_of"),
}
