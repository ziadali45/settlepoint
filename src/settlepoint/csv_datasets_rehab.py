"""CSV dataset definitions for sewer rehabilitation prioritisation.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Rows reach their plant through the
pipe's catchment.
"""

from __future__ import annotations

REHAB_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "rehab_candidates": (
        (
            "plant_code",
            "catchment_code",
            "pipe_code",
            "code",
            "assessed_on",
            "condition_grade",
            "condition_source",
            "criticality",
            "consequence",
            "hydraulic_deficiency_pct",
            "score",
            "band",
            "recommended_method",
            "estimated_cost_cents",
        ),
        "SELECT ct.plant_code, p.catchment_code, c.pipe_code, c.code,"
        " c.assessed_on, c.condition_grade, c.condition_source, c.criticality,"
        " c.consequence, c.hydraulic_deficiency_pct, c.score, c.band,"
        " c.recommended_method, c.estimated_cost_cents"
        " FROM rehab_candidates c JOIN pipe_segments p ON p.code = c.pipe_code"
        " JOIN catchments ct ON ct.code = p.catchment_code"
        " WHERE (? IS NULL OR ct.plant_code = ?)"
        " AND (? IS NULL OR c.assessed_on >= ?) AND (? IS NULL OR c.assessed_on <= ?)"
        " ORDER BY c.assessed_on, c.pipe_code, c.code",
    ),
    "rehab_schemes": (
        (
            "plant_code",
            "catchment_code",
            "programme_code",
            "candidate_code",
            "pipe_code",
            "code",
            "method",
            "status",
            "priority_score",
            "estimated_cost_cents",
            "actual_cost_cents",
            "delivered_on",
            "verified_on",
        ),
        "SELECT ct.plant_code, p.catchment_code, s.programme_code,"
        " s.candidate_code, s.pipe_code, s.code, s.method, s.status,"
        " s.priority_score, s.estimated_cost_cents, s.actual_cost_cents,"
        " s.delivered_on, s.verified_on"
        " FROM rehab_schemes s JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments ct ON ct.code = p.catchment_code"
        " WHERE (? IS NULL OR ct.plant_code = ?)"
        " AND (? IS NULL OR date(s.created_at) >= ?)"
        " AND (? IS NULL OR date(s.created_at) <= ?)"
        " ORDER BY s.priority_score DESC, s.code",
    ),
    "rehab_benefits": (
        (
            "plant_code",
            "catchment_code",
            "scheme_code",
            "pipe_code",
            "code",
            "measured_on",
            "infiltration_before_l_s",
            "infiltration_after_l_s",
            "collapses_avoided",
            "horizon_years",
            "basis",
        ),
        "SELECT ct.plant_code, p.catchment_code, b.scheme_code, s.pipe_code,"
        " b.code, b.measured_on, b.infiltration_before_l_s,"
        " b.infiltration_after_l_s, b.collapses_avoided, b.horizon_years, b.basis"
        " FROM rehab_benefits b JOIN rehab_schemes s ON s.code = b.scheme_code"
        " JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments ct ON ct.code = p.catchment_code"
        " WHERE (? IS NULL OR ct.plant_code = ?)"
        " AND (? IS NULL OR b.measured_on >= ?) AND (? IS NULL OR b.measured_on <= ?)"
        " ORDER BY b.measured_on, b.scheme_code, b.code",
    ),
}
