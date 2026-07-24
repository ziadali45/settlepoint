"""Handlers for asset resilience and sewer CCTV commands."""

from __future__ import annotations

from settlepoint import (
    cctv,
    cctv_defects,
    cctv_reports,
    resilience,
    resilience_options,
    resilience_plans,
    resilience_reports,
)
from settlepoint.cli_support import Handler, call, call_negative

RESILIENCE_HANDLERS: dict[str, Handler] = {
    "resilience_assess_add": call_negative(
        resilience.create_assessment,
        lambda r: r["risk_band"] in ("high", "extreme"),
        "actor",
        "code",
        "plant",
        "assessed_on",
        "consequence",
        "likelihood",
        asset_code="asset",
        basis="basis",
    ),
    "resilience_assess_list": call(resilience.list_assessments, "plant", "asset", "status", "band"),
    "resilience_exposure_set": call_negative(
        resilience.set_exposure,
        lambda r: int(r["exposure_level"]) >= 4,
        "actor",
        "code",
        "plant",
        "hazard",
        "scenario",
        "level",
        "assessed_on",
        asset_code="asset",
        note="note",
    ),
    "resilience_exposures": call(
        resilience.list_exposures, "plant", "hazard", "scenario", "min_level"
    ),
    "resilience_option_add": call(
        resilience_options.create_option,
        "actor",
        "code",
        "assessment",
        "name",
        "kind",
        "cost",
        "risk_reduction_pct",
    ),
    "resilience_option_list": call(
        resilience_options.list_options, "plant", "assessment", "status", "kind"
    ),
    "resilience_option_status": call(
        resilience_options.set_option_status,
        "actor",
        "code",
        "status",
        implemented_on="implemented_on",
    ),
    "resilience_plan_add": call(
        resilience_plans.create_plan,
        "actor",
        "code",
        "plant",
        "name",
        "horizon_year",
        budget="budget",
    ),
    "resilience_plan_list": call(resilience_plans.list_plans, "plant", "status"),
    "resilience_plan_show": call_negative(
        resilience_plans.get_plan, lambda r: bool(r["over_budget"]), "code"
    ),
    "resilience_plan_status": call(resilience_plans.set_plan_status, "actor", "code", "status"),
    "resilience_action_add": call(
        resilience_plans.add_action,
        "actor",
        "code",
        "plan",
        "title",
        "priority",
        "due_on",
        option_code="option",
        owner="owner",
        cost="cost",
    ),
    "resilience_action_list": call_negative(
        resilience_plans.list_actions,
        lambda rows: any(row["overdue"] for row in rows),
        "plan",
        "status",
        "as_of",
        overdue_only="overdue_only",
    ),
    "resilience_action_status": call(
        resilience_plans.set_action_status, "actor", "code", "status", completed_on="completed_on"
    ),
    "resilience_summary": call_negative(
        resilience_reports.resilience_summary,
        lambda r: r["partial"] or bool(r["extreme_assessments"] or r["overdue_actions"]),
        "plant",
        "since",
        "until",
    ),
    "resilience_trend": call_negative(resilience_reports.resilience_trend, "partial", "plant"),
    "resilience_compare": call_negative(
        resilience_reports.compare_resilience, "partial", "since", "until"
    ),
    "cctv_codes": call(lambda store: cctv.defect_catalogue()),
    "cctv_survey_add": call(
        cctv.create_survey,
        "actor",
        "code",
        "pipe",
        "surveyed_on",
        "surveyed_length_m",
        direction="direction",
        crew="crew",
        status="status",
    ),
    "cctv_survey_list": call(cctv.list_surveys, "pipe", "plant", "status", "since", "until"),
    "cctv_survey_show": call_negative(
        cctv.get_survey, lambda r: int(r["overall_grade"]) >= 4, "code"
    ),
    "cctv_defect_add": call_negative(
        cctv_defects.add_defect,
        lambda r: int(r["severity"]) >= 4,
        "actor",
        "code",
        "survey",
        "defect_code",
        "chainage_m",
        clock_position="clock_position",
        extent_pct="extent_pct",
        note="note",
    ),
    "cctv_defects": call(cctv_defects.list_defects, "survey", "pipe", "category", "min_severity"),
    "cctv_grade": call_negative(
        cctv_defects.segment_grade, lambda r: r["partial"] or (r["overall_grade"] or 0) >= 4, "pipe"
    ),
    "cctv_coverage": call_negative(
        cctv_reports.cctv_coverage,
        lambda r: r["partial"] or (r["coverage_pct"] or 0) < 50,
        "plant",
        "since",
        "until",
    ),
    "cctv_summary": call_negative(
        cctv_reports.cctv_summary,
        lambda r: r["partial"] or bool(r["grade_distribution"]["5"]),
        "plant",
        "since",
        "until",
    ),
    "cctv_trend": call_negative(cctv_reports.cctv_trend, "partial", "plant"),
    "cctv_compare": call_negative(cctv_reports.compare_cctv, "partial", "since", "until"),
}
