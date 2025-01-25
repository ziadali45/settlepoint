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

from settlepoint import entities, lab_capacity, lab_qa, specs
from settlepoint.errors import conflict, duplicate, invalid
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


def evaluate_study(kind: str, method: Row, values: Row) -> tuple[str, list[str]]:
    """Pass/fail/incomplete for one study against the stated bands.

    A study missing the measurements its kind is judged on is
    incomplete, never a pass: absence of evidence is not validation.
    """
    problems: list[str] = []
    if kind == "linearity":
        if values["r_squared"] is None or values["slope"] is None:
            return "incomplete", ["missing_linearity_metrics"]
        if float(values["r_squared"]) < LINEARITY_MIN_R_SQUARED:
            problems.append("r_squared_below_minimum")
        if not LINEARITY_SLOPE_MIN <= float(values["slope"]) <= LINEARITY_SLOPE_MAX:
            problems.append("slope_outside_band")
    elif kind == "lod_loq":
        if values["lod"] is None or values["loq"] is None:
            return "incomplete", ["missing_detection_limits"]
        if float(values["lod"]) <= 0:
            problems.append("lod_not_positive")
        if float(values["loq"]) > float(method["reporting_limit"]):
            problems.append("loq_above_reporting_limit")
    elif kind == "recovery":
        if values["recovery_pct"] is None:
            return "incomplete", ["missing_recovery"]
        if not lab_qa.RECOVERY_MIN_PCT <= float(values["recovery_pct"]) <= lab_qa.RECOVERY_MAX_PCT:
            problems.append("recovery_outside_band")
    elif kind == "precision":
        if values["rsd_pct"] is None:
            return "incomplete", ["missing_rsd"]
        if float(values["rsd_pct"]) > PRECISION_MAX_RSD_PCT:
            problems.append("rsd_above_maximum")
    return ("fail" if problems else "pass"), problems


def record_study(
    store: Store,
    actor: str | None,
    code: str,
    method_code: str,
    studied_on: str,
    study_kind: str,
    *,
    study_replicates: int = 1,
    study_analyst: str = "",
    study_slope: float | None = None,
    study_intercept: float | None = None,
    study_r_squared: float | None = None,
    study_lod: float | None = None,
    study_loq: float | None = None,
    study_recovery_pct: float | None = None,
    study_rsd_pct: float | None = None,
) -> Row:
    """Record a validation study; verdict is computed, never stated."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(study_kind, STUDY_KINDS, "kind")
    day = specs.parse_date(studied_on, "studied_on").isoformat()
    replicates = specs.require_whole(study_replicates, "replicates", 1, 100000)
    values: Row = {
        "slope": specs.optional_positive(study_slope, "slope")
        if study_slope is not None
        else None,
        "intercept": specs.require_finite(study_intercept, "intercept")
        if study_intercept is not None
        else None,
        "r_squared": study_r_squared,
        "lod": study_lod,
        "loq": study_loq,
        "recovery_pct": study_recovery_pct,
        "rsd_pct": study_rsd_pct,
    }
    for field in ("r_squared", "lod", "loq", "recovery_pct", "rsd_pct"):
        if values[field] is not None:
            values[field] = specs.require_non_negative(float(values[field]), field)
    if values["r_squared"] is not None and float(values["r_squared"]) > 1.0:
        raise invalid("r_squared", "must be between 0 and 1")
    if values["lod"] is not None and values["loq"] is not None:
        if float(values["loq"]) < float(values["lod"]):
            raise invalid("loq", "must not be below lod")
    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", method_code)
        if method["status"] == "retired":
            raise conflict("a retired method cannot take new studies")
        if store.exists("lab_validation_studies", code):
            raise duplicate("validation study", code)
        verdict, problems = evaluate_study(kind, method, values)
        store.insert_row(
            "lab_validation_studies",
            {
                "code": code,
                "method_code": method["code"],
                "studied_on": day,
                "kind": kind,
                "analyst": study_analyst.strip(),
                "replicates": replicates,
                **values,
                "verdict": verdict,
                "problems": ",".join(problems),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "study", "lab_method", str(method["code"]), f"{kind} {verdict}")
    row = store.fetch_code("lab_validation_studies", "validation study", code)
    return {**row, "problems": row["problems"].split(",") if row["problems"] else []}


def set_method_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a method through its lifecycle, evidence gates enforced.

    ``validated`` needs at least one passing study; ``approved``
    additionally needs an uncertainty budget with components, so a
    method cannot reach routine use on a promise.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, METHOD_STATUSES, "status")
    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", code)
        specs.require_transition(
            "lab method", METHOD_TRANSITIONS, str(method["status"]), target
        )
        if target in ("validated", "approved"):
            passing = store.query_one_required(
                "SELECT COUNT(*) AS n FROM lab_validation_studies"
                " WHERE method_code = ? AND verdict = 'pass'",
                (method["code"],),
            )
            if int(passing["n"]) == 0:
                raise conflict(f"method {method['code']} has no passing validation study")
        if target == "approved":
            budgets = store.query_one_required(
                "SELECT COUNT(*) AS n FROM lab_uncertainty_budgets b"
                " WHERE b.method_code = ? AND EXISTS"
                " (SELECT 1 FROM lab_uncertainty_components c WHERE c.budget_code = b.code)",
                (method["code"],),
            )
            if int(budgets["n"]) == 0:
                raise conflict(f"method {method['code']} has no uncertainty budget")
        store.execute(
            "UPDATE lab_methods SET status = ? WHERE code = ?", (target, method["code"])
        )
        store.audit(actor, "status", "lab_method", str(method["code"]), target)
    return get_method(store, str(method["code"]))


def review_method(
    store: Store, actor: str | None, code: str, reviewed_on: str
) -> Row:
    """Record a method review; next due counts from the review day."""
    actor = require_actor(actor)
    reviewed = specs.parse_date(reviewed_on, "reviewed_on")
    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", code)
        if method["status"] == "retired":
            raise conflict("a retired method is not reviewed")
        if method["last_reviewed_on"] and reviewed.isoformat() < str(
            method["last_reviewed_on"]
        ):
            raise invalid("reviewed_on", "must not precede the last review")
        next_review = reviewed + timedelta(days=int(method["review_interval_days"]))
        store.execute(
            "UPDATE lab_methods SET last_reviewed_on = ?, next_review_on = ?"
            " WHERE code = ?",
            (reviewed.isoformat(), next_review.isoformat(), method["code"]),
        )
        store.audit(actor, "review", "lab_method", str(method["code"]), reviewed.isoformat())
    return get_method(store, str(method["code"]))


def review_due(
    store: Store,
    plant_code: str | None = None,
    *,
    as_of: str | None = None,
    within_days: int = 30,
) -> Row:
    """Methods due or overdue for review, most overdue first."""
    plant = specs.optional_code(plant_code, "plant")
    day = specs.as_of_day(as_of)
    horizon = day + timedelta(days=specs.require_within_days(within_days))
    rows = store.query_all(
        "SELECT *, CAST(julianday(?) - julianday(next_review_on) AS INTEGER)"
        " AS days_overdue FROM lab_methods"
        " WHERE status <> 'retired' AND next_review_on <= ?"
        " AND (? IS NULL OR plant_code = ?)"
        " ORDER BY next_review_on, code",
        (day.isoformat(), horizon.isoformat(), plant, plant),
    )
    methods = [
        {**row, "overdue": int(row["days_overdue"]) > 0} for row in rows
    ]
    return {
        "plant_code": plant,
        "as_of": day.isoformat(),
        "within_days": within_days,
        "due": len(methods),
        "overdue": sum(1 for method in methods if method["overdue"]),
        "methods": methods,
        "partial": False,
    }
