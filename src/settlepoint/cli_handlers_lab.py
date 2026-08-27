"""Handlers for lab capacity and analytical method commands."""

from __future__ import annotations

from settlepoint import (
    lab_analysts,
    lab_capacity,
    lab_capacity_cost,
    lab_capacity_plan,
    lab_method_reports,
    lab_method_studies,
    lab_methods,
    lab_uncertainty,
)
from settlepoint.cli_support import Handler, call, call_negative

LAB_HANDLERS: dict[str, Handler] = {
    "lab_capacity_resource_add": call(
        lab_capacity.create_resource,
        "actor",
        "code",
        "plant",
        resource_name="name",
        resource_kind="kind",
        resource_method_group="method_group",
        resource_daily_capacity="daily_capacity",
    ),
    "lab_capacity_resource_list": call(
        lab_capacity.list_resources, "plant", "method_group", "status"
    ),
    "lab_capacity_resource_show": call(lab_capacity.get_resource, "code"),
    "lab_capacity_resource_status": call_negative(
        lab_capacity.set_resource_status,
        lambda r: r["status"] != "active",
        "actor",
        "code",
        "status",
    ),
    "lab_capacity_analyst_add": call(
        lab_analysts.create_analyst,
        "actor",
        "code",
        "plant",
        analyst_name="name",
        analyst_daily_capacity="daily_capacity",
        analyst_overtime_per_hour="overtime_per_hour",
    ),
    "lab_capacity_analyst_list": call(lab_analysts.list_analysts, "plant", "status"),
    "lab_capacity_analyst_skill": call(
        lab_analysts.set_analyst_skill,
        "actor",
        "analyst",
        skill_method_group="method_group",
        skill_proficiency="proficiency",
        skill_certified_on="certified_on",
        skill_expires_on="expires_on",
    ),
    "lab_capacity_shift_add": call(
        lab_analysts.record_shift,
        "actor",
        "code",
        "analyst",
        "shift_date",
        "shift_name",
        shift_hours="hours",
        shift_status="status",
    ),
    "lab_capacity_day_record": call_negative(
        lab_capacity.record_capacity_day,
        lambda r: int(r["backlog_samples"]) > 0,
        "actor",
        "code",
        "plant",
        day_method_group="method_group",
        day="day",
        demand_samples="demand_samples",
        completed_samples="completed_samples",
        backlog_samples="backlog_samples",
        day_overtime="overtime_cost",
        outsourced_samples="outsourced_samples",
        day_outsource_cost="outsource_cost",
    ),
    "lab_capacity_forecast": call_negative(
        lab_capacity_plan.forecast_demand,
        lambda r: r["partial"] or int(r["excess_samples"]) > 0,
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_utilisation": call_negative(
        lab_capacity_plan.utilisation,
        lambda r: r["partial"] or bool(r["over_capacity_groups"]),
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_backlog": call_negative(
        lab_capacity_plan.backlog_ageing, lambda r: int(r["overdue"]) > 0, "plant", "as_of"
    ),
    "lab_capacity_cost_compare": call_negative(
        lab_capacity_cost.cost_compare,
        lambda r: int(r["excess_samples"]) > 0,
        "plant",
        "since",
        "until",
        "overtime_per_sample",
        "outsource_per_sample",
        overtime_samples_per_hour="overtime_samples_per_hour",
    ),
    "lab_capacity_what_if": call_negative(
        lab_capacity_cost.what_if,
        lambda r: int(r["excess_after"]) > 0,
        "plant",
        "since",
        "until",
        "method_group",
        add_resource_capacity="add_resource_capacity",
        add_analyst_capacity="add_analyst_capacity",
        outsource_per_sample="outsource_per_sample",
    ),
    "lab_capacity_summary": call_negative(
        lab_capacity_cost.capacity_summary,
        lambda r: r["partial"] or int(r["backlog_samples"]) > 0,
        "plant",
        "since",
        "until",
    ),
    "lab_capacity_trend": call_negative(lab_capacity_cost.capacity_trend, "partial", "plant"),
    "lab_capacity_compare": call_negative(
        lab_capacity_cost.compare_capacity, "partial", "since", "until"
    ),
}


LAB_HANDLERS.update(
    {
        "lab_method_add": call(
            lab_methods.create_method,
            "actor",
            "code",
            "plant",
            method_name="name",
            method_parameter="parameter",
            method_technique="technique",
            method_reporting_limit="reporting_limit",
            method_qc_target="qc_target",
            method_qc_sd="qc_sd",
            method_version_label="version_label",
            method_review_interval_days="review_interval_days",
            method_last_reviewed_on="last_reviewed_on",
        ),
        "lab_method_list": call(lab_methods.list_methods, "plant", "status", "parameter"),
        "lab_method_show": call(lab_methods.get_method, "code"),
        "lab_method_status": call_negative(
            lab_methods.set_method_status,
            lambda r: r["status"] in ("suspended", "retired"),
            "actor",
            "code",
            "status",
        ),
        "lab_method_review": call(lab_method_studies.review_method, "actor", "code", "reviewed_on"),
        "lab_method_study_add": call_negative(
            lab_method_studies.record_study,
            lambda r: r["verdict"] != "pass",
            "actor",
            "code",
            "method",
            "studied_on",
            study_kind="kind",
            study_replicates="replicates",
            study_analyst="analyst",
            study_slope="slope",
            study_intercept="intercept",
            study_r_squared="r_squared",
            study_lod="lod",
            study_loq="loq",
            study_recovery_pct="recovery_pct",
            study_rsd_pct="rsd_pct",
        ),
        "lab_method_budget_add": call(
            lab_uncertainty.create_budget,
            "actor",
            "code",
            "method",
            "assessed_on",
            "measurand_value",
            budget_coverage_factor="coverage_factor",
        ),
        "lab_method_component_add": call(
            lab_uncertainty.add_component,
            "actor",
            "budget",
            component_name="name",
            component_distribution="distribution",
            component_input_value="input_value",
            component_sensitivity="sensitivity",
        ),
        "lab_method_budget_show": call_negative(lab_uncertainty.get_budget, "partial", "code"),
        "lab_method_qc_add": call_negative(
            lab_uncertainty.record_qc,
            lambda r: r["verdict"] != "accept",
            "actor",
            "code",
            "method",
            "measured_on",
            "measured_value",
            qc_analyst="analyst",
        ),
        "lab_method_qc_chart": call_negative(
            lab_uncertainty.qc_chart, lambda r: r["partial"] or int(r["rejects"]) > 0, "method"
        ),
        "lab_method_review_due": call_negative(
            lab_method_studies.review_due,
            lambda r: int(r["overdue"]) > 0,
            "plant",
            as_of="as_of",
            within_days="within_days",
        ),
        "lab_method_summary": call_negative(
            lab_method_reports.method_summary,
            lambda r: (
                r["partial"] or int(r["overdue_reviews"]) > 0 or int(r["failing_studies"]) > 0
            ),
            "plant",
            "since",
            "until",
        ),
        "lab_method_trend": call_negative(lab_method_reports.method_trend, "partial", "plant"),
        "lab_method_compare": call_negative(
            lab_method_reports.compare_methods, "partial", "since", "until"
        ),
    }
)
