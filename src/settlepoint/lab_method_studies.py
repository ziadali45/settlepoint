"""Validation studies and review clock for analytical methods.

A method is validated by studies (linearity, detection limits,
recovery, precision); acceptance bands are stated constants here,
not buried in queries. Methods are reviewed on a stated interval.
The method register and status lifecycle stay in ``lab_methods``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import lab_qa, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.lab_methods import get_method
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
STUDY_KINDS = ("linearity", "lod_loq", "recovery", "precision")
# Acceptance bands: linearity r-squared at least 0.995 with slope
# within 10% of unity; recovery reuses the lab_qa spike band;
# precision relative standard deviation at most 10%; the LOQ must
# sit at or below the method reporting limit.
LINEARITY_MIN_R_SQUARED = 0.995
LINEARITY_SLOPE_MIN = 0.9
LINEARITY_SLOPE_MAX = 1.1
PRECISION_MAX_RSD_PCT = 10.0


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
        "slope": specs.optional_positive(study_slope, "slope") if study_slope is not None else None,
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
    if (
        values["lod"] is not None
        and values["loq"] is not None
        and float(values["loq"]) < float(values["lod"])
    ):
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
