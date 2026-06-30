"""Handlers for storm overflow compliance return commands."""

from __future__ import annotations

from settlepoint import (
    storm_compliance,
    storm_compliance_reports,
    storm_compliance_trends,
    storm_compliance_workflow,
    storm_investigations,
    storm_periods,
)
from settlepoint.cli_support import Handler, call, call_negative, report_handlers

STORM_COMPLIANCE_HANDLERS: dict[str, Handler] = {
    "storm_target_add": call(
        storm_compliance.create_target,
        "actor",
        "code",
        "catchment",
        "effective_from",
        "max_spills",
        "max_duration_hours",
        effective_to="effective_to",
        max_dry_spills="max_dry_spills",
    ),
    "storm_target_list": call(storm_compliance.list_targets, "catchment", "plant"),
    "storm_target_show": call(storm_compliance.get_target, "code"),
    "storm_monitor_record": call_negative(
        storm_compliance.record_monitor_day,
        "partial",
        "actor",
        "catchment",
        "read_on",
        "rainfall_mm",
        monitor_uptime_pct="uptime_pct",
        gauge_status="gauge_status",
    ),
    "storm_monitor_list": call(
        storm_compliance.list_monitor_days, "catchment", "plant", "since", "until"
    ),
    "storm_period_add": call(
        storm_periods.create_period,
        "actor",
        "code",
        "plant",
        "kind",
        "period_start",
        "period_end",
        "due_on",
        note="note",
        supersedes="supersedes",
    ),
    "storm_period_list": call(storm_periods.list_periods, "plant", "status", "kind"),
    "storm_period_show": call_negative(storm_periods.get_period, "partial", "code"),
    "storm_period_freeze": call_negative(
        storm_compliance_workflow.freeze_period, "partial", "actor", "code"
    ),
    "storm_check_set": call_negative(
        storm_compliance_workflow.set_check,
        lambda r: any(c["status"] in ("pending", "fail") for c in r["checks"]),
        "actor",
        "code",
        check_key="check",
        status="status",
        checked_on="checked_on",
        note="note",
    ),
    "storm_period_sign_off": call(
        storm_compliance_workflow.sign_off_period, "actor", "code", signed_off_on="signed_off_on"
    ),
    "storm_period_submit": call_negative(
        storm_compliance_workflow.submit_period,
        "submitted_late",
        "actor",
        "code",
        submitted_on="submitted_on",
    ),
    "storm_period_supersede": call_negative(
        storm_compliance_workflow.supersede_period,
        lambda r: r["status"] == "superseded",
        "actor",
        "code",
        note="note",
    ),
    "storm_investigation_open": call_negative(
        storm_investigations.open_investigation,
        "partial",
        "actor",
        "code",
        "overflow",
        "opened_on",
        "due_on",
        owner="owner",
    ),
    "storm_investigation_list": call_negative(
        storm_investigations.list_investigations,
        lambda rows: any(row["overdue"] for row in rows),
        "status",
        "catchment",
        as_of="as_of",
    ),
    "storm_investigation_show": call_negative(
        storm_investigations.get_investigation,
        lambda r: bool(r["overdue"] or r["partial"]),
        "code",
        as_of="as_of",
    ),
    "storm_investigation_status": call_negative(
        storm_investigations.transition_investigation,
        lambda r: r["status"] == "escalated",
        "actor",
        "code",
        "status",
        root_cause="root_cause",
        finding="finding",
        owner="owner",
        closed_on="closed_on",
    ),
    "storm_classification": call_negative(
        storm_compliance_reports.classification_report,
        lambda r: bool(r["partial"]) or r["classification"] != "compliant",
        "catchment",
        "since",
        "until",
    ),
    "storm_rainfall_adjusted": call_negative(
        storm_compliance_reports.rainfall_adjusted, "partial", "plant", "since", "until"
    ),
    "storm_completeness": call_negative(
        storm_compliance_reports.completeness_report, "partial", "code"
    ),
    "storm_dry_spills": call_negative(
        storm_compliance_reports.dry_spills, "partial", "plant", "since", "until"
    ),
    "storm_watchlist": call_negative(
        storm_compliance_reports.watchlist, "partial", "plant", "since", "until", as_of="as_of"
    ),
    **report_handlers(
        "storm",
        storm_compliance_reports.summary,
        storm_compliance_trends.trend,
        storm_compliance_trends.compare,
        lambda r: bool(r["partial"]) or int(r["classifications"]["breach"]) > 0,
    ),
    "storm_catchment_compare": call_negative(
        storm_compliance_trends.catchment_compare, "partial", "plant", "since", "until"
    ),
    "storm_year_on_year": call_negative(
        storm_compliance_trends.year_on_year, "partial", "plant", "year"
    ),
}
