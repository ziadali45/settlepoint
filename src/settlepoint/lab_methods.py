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

from settlepoint import entities, lab_capacity, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.lab_method_studies import STUDY_KINDS as STUDY_KINDS
from settlepoint.lab_method_studies import record_study as record_study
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
        method_parameter, specs.PARAMETER_UNITS.get(method_parameter.strip().lower(), ("",))[0]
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
            "reporting_limit": specs.require_positive(method_reporting_limit, "reporting_limit"),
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


_METHOD_LIST = queries.ChoiceList(
    "lab_methods", "plant_code, parameter, code", METHOD_STATUSES, "parameter", specs.PARAMETERS
)


def list_methods(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    parameter: str | None = None,
) -> list[Row]:
    return queries.plant_choice_rows(store, _METHOD_LIST, plant_code, status, parameter)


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
        specs.require_transition("lab method", METHOD_TRANSITIONS, str(method["status"]), target)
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
        store.execute("UPDATE lab_methods SET status = ? WHERE code = ?", (target, method["code"]))
        store.audit(actor, "status", "lab_method", str(method["code"]), target)
    return get_method(store, str(method["code"]))


def review_method(store: Store, actor: str | None, code: str, reviewed_on: str) -> Row:
    """Record a method review; next due counts from the review day."""
    actor = require_actor(actor)
    reviewed = specs.parse_date(reviewed_on, "reviewed_on")
    with store.transaction():
        method = store.fetch_code("lab_methods", "lab method", code)
        if method["status"] == "retired":
            raise conflict("a retired method is not reviewed")
        if method["last_reviewed_on"] and reviewed.isoformat() < str(method["last_reviewed_on"]):
            raise invalid("reviewed_on", "must not precede the last review")
        next_review = reviewed + timedelta(days=int(method["review_interval_days"]))
        store.execute(
            "UPDATE lab_methods SET last_reviewed_on = ?, next_review_on = ? WHERE code = ?",
            (reviewed.isoformat(), next_review.isoformat(), method["code"]),
        )
        store.audit(actor, "review", "lab_method", str(method["code"]), reviewed.isoformat())
    return get_method(store, str(method["code"]))


def review_due(
    store: Store, plant_code: str | None = None, *, as_of: str | None = None, within_days: int = 30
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
    methods = [{**row, "overdue": int(row["days_overdue"]) > 0} for row in rows]
    return {
        "plant_code": plant,
        "as_of": day.isoformat(),
        "within_days": within_days,
        "due": len(methods),
        "overdue": sum(1 for method in methods if method["overdue"]),
        "methods": methods,
        "partial": False,
    }
