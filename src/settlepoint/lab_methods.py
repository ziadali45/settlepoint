"""Analytical methods and their validation studies.

Bench QA checks in ``lab_qa`` judge single results; this module
judges the method itself. A method is validated by studies
(linearity, detection limits, recovery, precision), carries an
uncertainty budget and QC control limits (``lab_uncertainty``),
and is reviewed on a stated interval. Acceptance bands are stated
constants, documented here, not buried in queries.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import entities, lab_capacity, specs
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
METHOD_STATUSES = ("draft", "validated", "approved", "suspended", "retired")
METHOD_TRANSITIONS = {
    "draft": ("validated", "retired"),
    "validated": ("approved", "retired"),
    "approved": ("suspended", "retired"),
    "suspended": ("approved", "retired"),
    "retired": (),
}
STUDY_KINDS = ("linearity", "lod_loq", "recovery", "precision")
# Acceptance bands: linearity r-squared at least 0.995 with slope
# within 10% of unity; recovery reuses the lab_qa spike band;
# precision relative standard deviation at most 10%; the LOQ must
# sit at or below the method reporting limit.
LINEARITY_MIN_R_SQUARED = 0.995
LINEARITY_SLOPE_MIN = 0.9
LINEARITY_SLOPE_MAX = 1.1
PRECISION_MAX_RSD_PCT = 10.0
METHOD_REGISTRY = entities.Registry("lab_methods", "lab method", "lab_method")


def create_method(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    method_name: str,
    method_parameter: str,
    method_technique: str,
    method_reporting_limit: float,
    method_qc_target: float,
    method_qc_sd: float,
    *,
    method_version_label: str = "1",
    method_review_interval_days: int = 365,
    method_last_reviewed_on: str | None = None,
) -> Row:
    """Register an analytical method in draft, review clock running."""
    parameter, unit = specs.check_parameter_unit(
        method_parameter,
        specs.PARAMETER_UNITS.get(method_parameter.strip().lower(), ("",))[0],
    )
    interval = specs.require_whole(method_review_interval_days, "review_interval_days", 1, 3650)
    reviewed = (
        specs.parse_date(method_last_reviewed_on, "last_reviewed_on")
        if method_last_reviewed_on
        else specs.now_utc().date()
    )
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        METHOD_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(method_name, "name"),
            "parameter": parameter,
            "method_group": lab_capacity.PARAMETER_GROUPS[parameter],
            "technique": specs.require_text(method_technique, "technique"),
            "version_label": specs.require_text(method_version_label, "version_label"),
            "status": "draft",
            "unit": unit,
            "reporting_limit": specs.require_positive(
                method_reporting_limit, "reporting_limit"
            ),
            "qc_target": specs.require_finite(method_qc_target, "qc_target"),
            "qc_sd": specs.require_positive(method_qc_sd, "qc_sd"),
            "review_interval_days": interval,
            "last_reviewed_on": reviewed.isoformat(),
            "next_review_on": (reviewed + timedelta(days=interval)).isoformat(),
        },
        get_method,
        audit_detail=parameter,
    )


def get_method(store: Store, code: str) -> Row:
    method = store.fetch_code("lab_methods", "lab method", code)
    counts = store.query_one_required(
        "SELECT (SELECT COUNT(*) FROM lab_validation_studies WHERE method_code = ?)"
        " AS studies,"
        " (SELECT COUNT(*) FROM lab_validation_studies"
        " WHERE method_code = ? AND verdict = 'pass') AS passing_studies,"
        " (SELECT COUNT(*) FROM lab_uncertainty_budgets WHERE method_code = ?)"
        " AS budgets,"
        " (SELECT COUNT(*) FROM lab_qc_results WHERE method_code = ?"
        " AND verdict = 'reject') AS qc_rejects",
        (method["code"], method["code"], method["code"], method["code"]),
    )
    studies = store.query_all(
        "SELECT * FROM lab_validation_studies WHERE method_code = ?"
        " ORDER BY studied_on DESC, code DESC",
        (method["code"],),
    )
    return {
        **method,
        "studies": int(counts["studies"]),
        "passing_studies": int(counts["passing_studies"]),
        "uncertainty_budgets": int(counts["budgets"]),
        "qc_rejects": int(counts["qc_rejects"]),
        "validation_studies": studies,
    }


def list_methods(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    parameter: str | None = None,
) -> list[Row]:
    return store.list_rows(
        "lab_methods",
        "plant_code, parameter, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, METHOD_STATUSES, "status"),
            "parameter": specs.optional_choice(parameter, specs.PARAMETERS, "parameter"),
        },
    )
