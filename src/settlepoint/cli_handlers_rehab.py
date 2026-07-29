"""Handlers for sewer rehabilitation prioritisation commands."""

from __future__ import annotations

from settlepoint import (
    rehab_benefit_reports,
    rehab_benefits,
    rehab_candidate_assessment,
    rehab_candidates,
    rehab_programmes,
    rehab_scheme_options,
    rehab_schemes,
)
from settlepoint.cli_support import Handler, call, call_negative

REHAB_HANDLERS: dict[str, Handler] = {
    "rehab_candidate_assess": call_negative(
        rehab_candidate_assessment.assess_pipe,
        lambda r: r["partial"] or r["band"] in ("critical", "high"),
        "pipe",
        criticality="criticality",
        consequence="consequence",
        hydraulic_deficiency_pct="hydraulic_deficiency_pct",
        as_of="as_of",
    ),
    "rehab_candidate_add": call_negative(
        rehab_candidates.record_candidate,
        lambda r: not r["assessed"] or r["band"] in ("critical", "high"),
        "actor",
        "code",
        "pipe",
        "assessed_on",
        criticality="criticality",
        consequence="consequence",
        hydraulic_deficiency_pct="hydraulic_deficiency_pct",
        infiltration_l_s="infiltration_l_s",
        basis="basis",
    ),
    "rehab_candidate_list": call(rehab_candidates.list_candidates, "catchment", "band"),
    "rehab_candidate_show": call(rehab_candidates.get_candidate, "code"),
    "rehab_ranking": call_negative(
        rehab_candidates.candidate_ranking, "partial", "catchment", "as_of"
    ),
    "rehab_programme_add": call(
        rehab_programmes.create_programme,
        "actor",
        "code",
        "catchment",
        programme_name="name",
        programme_budget_year="budget_year",
        programme_budget="budget",
        programme_starts_on="starts_on",
        programme_ends_on="ends_on",
        programme_min_score="min_score",
    ),
    "rehab_programme_list": call(rehab_programmes.list_programmes, "catchment", "status"),
    "rehab_programme_show": call_negative(rehab_programmes.get_programme, "partial", "code"),
    "rehab_programme_generate": call_negative(
        rehab_programmes.generate_programme, "partial", "actor", "code", "generated_on"
    ),
    "rehab_programme_status": call_negative(
        rehab_programmes.set_programme_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
    ),
    "rehab_scheme_add": call(
        rehab_schemes.create_scheme,
        "actor",
        "code",
        "candidate",
        programme_code="programme",
        method="method",
        rationale="rationale",
    ),
    "rehab_scheme_list": call(rehab_schemes.list_schemes, "programme", "catchment", "status"),
    "rehab_scheme_show": call_negative(rehab_schemes.get_scheme, "partial", "code"),
    "rehab_scheme_status": call_negative(
        rehab_schemes.set_scheme_status,
        lambda r: r["status"] in ("rejected", "cancelled"),
        "actor",
        "code",
        "status",
        planned_start_on="planned_start_on",
        planned_end_on="planned_end_on",
        delivered_on="delivered_on",
        actual_cost="actual_cost",
    ),
    "rehab_option_seed": call(rehab_scheme_options.seed_options, "actor", "scheme"),
    "rehab_option_add": call(
        rehab_scheme_options.add_option,
        "actor",
        "scheme",
        "method",
        "estimated_cost",
        "design_life_years",
        capacity_change_pct="capacity_change_pct",
        disruption="disruption",
        rationale="rationale",
    ),
    "rehab_option_select": call(rehab_scheme_options.select_option, "actor", "scheme", "method"),
    "rehab_options": call(rehab_scheme_options.list_options, "scheme"),
    "rehab_verify_add": call_negative(
        rehab_benefits.record_verification,
        lambda r: not r["passed"],
        "actor",
        "code",
        "scheme",
        "verified_on",
        verification_method="method",
        post_condition_grade="post_condition_grade",
        infiltration_l_s="infiltration_l_s",
        inspector="inspector",
        note="note",
    ),
    "rehab_benefit_add": call_negative(
        rehab_benefits.record_benefit,
        lambda r: float(r["infiltration_reduction_l_s"]) <= 0,
        "actor",
        "code",
        "scheme",
        "measured_on",
        "infiltration_before_l_s",
        "infiltration_after_l_s",
        horizon_years="horizon_years",
        basis="basis",
    ),
    "rehab_benefits": call_negative(
        rehab_benefit_reports.benefit_summary,
        lambda r: r["partial"] or bool(r["schemes_without_reduction"]),
        "catchment",
        "programme",
    ),
    "rehab_summary": call_negative(
        rehab_benefit_reports.rehab_summary, "partial", "catchment", "since", "until"
    ),
    "rehab_trend": call_negative(rehab_benefit_reports.rehab_trend, "partial", "catchment"),
    "rehab_compare": call_negative(
        rehab_benefit_reports.rehab_compare, "partial", "since", "until"
    ),
    "rehab_watchlist": call_negative(
        rehab_benefit_reports.rehab_watchlist,
        lambda r: r["partial"] or bool(r["schemes"]),
        "catchment",
        "as_of",
    ),
}
