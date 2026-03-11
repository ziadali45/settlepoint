"""Post-rehab verification and measured benefit tracking.

Delivery is not benefit. A scheme is verified against a fresh
condition record -- post-rehab grade at most 2 and better than
the pre-rehab grade -- and benefit is tracked in measured
infiltration before and after, converted to cubic metres a
year, beside an explicit collapses-avoided estimate. That
estimate is never presented as a count: it is the stated
annual collapse hazard for the pre-rehab grade, per kilometre,
times the scheme length and horizon, less the residual hazard
at the verified post-rehab grade, and the basis text naming
those rates is stored with every record.
"""

from __future__ import annotations

from typing import Any

from settlepoint import queries, ranking, rehab_schemes, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
VERIFICATION_METHODS = ("cctv", "visual", "sonar", "pressure", "smoke_test")
# A verified pipe must grade no worse than this after the work.
PASS_MAX_GRADE = 2
# Stated annual collapse hazard per kilometre by condition
# grade; the basis for every collapses-avoided estimate.
COLLAPSE_HAZARD_PER_KM_YEAR = {1: 0.001, 2: 0.004, 3: 0.015, 4: 0.05, 5: 0.15}
SECONDS_PER_YEAR = 365.25 * 24 * 3600


def verification_verdict(pre_grade: int | None, post_grade: int) -> Row:
    """Pass only on a sound grade that improved on the old one."""
    improved = pre_grade is None or post_grade < pre_grade
    passed = post_grade <= PASS_MAX_GRADE and improved
    return {
        "passed": passed,
        "grade_improvement": (pre_grade - post_grade) if pre_grade is not None else None,
        "pass_max_grade": PASS_MAX_GRADE,
    }


def _dress_verification(row: Row) -> Row:
    row["passed"] = bool(row["passed"])
    return row


def list_verifications(store: Store, scheme_code: str) -> list[Row]:
    scheme = rehab_schemes.get_scheme(store, scheme_code)
    rows = store.query_all(
        "SELECT * FROM rehab_verifications WHERE scheme_code = ? ORDER BY verified_on, code",
        (scheme["code"],),
    )
    return [_dress_verification(row) for row in rows]


def record_verification(
    store: Store,
    actor: str | None,
    code: str,
    scheme_code: str,
    verified_on: str,
    verification_method: str,
    post_condition_grade: int,
    *,
    infiltration_l_s: float | None = None,
    inspector: str = "",
    note: str = "",
) -> Row:
    """Record post-rehab condition against a delivered scheme.

    A failing verification is recorded, not refused: it is the
    evidence that keeps the scheme unverified and the rework
    conversation honest. Only a passing record lets the scheme
    move to verified.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(verified_on, "verified_on")
    method = specs.require_choice(verification_method, VERIFICATION_METHODS, "method")
    grade = specs.require_condition_grade(post_condition_grade, "post_condition_grade")
    infiltration = specs.optional_non_negative({"infiltration_l_s": infiltration_l_s})[
        "infiltration_l_s"
    ]
    with store.transaction():
        scheme = rehab_schemes.get_scheme(store, scheme_code)
        if scheme["status"] not in ("delivered", "verified"):
            raise conflict("only a delivered scheme can be verified")
        if scheme["delivered_on"] and day.isoformat() < str(scheme["delivered_on"]):
            raise invalid("verified_on", "must not precede delivery")
        if store.exists("rehab_verifications", code):
            raise duplicate("rehab verification", code)
        verdict = verification_verdict(scheme["pre_condition_grade"], grade)
        store.insert_row(
            "rehab_verifications",
            {
                "code": code,
                "scheme_code": scheme["code"],
                "verified_on": day.isoformat(),
                "method": method,
                "post_condition_grade": grade,
                "infiltration_l_s": infiltration,
                "passed": 1 if verdict["passed"] else 0,
                "inspector": specs.optional_text(inspector, "inspector"),
                "note": specs.optional_text(note, "note"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(
            actor,
            "verify",
            "rehab_scheme",
            str(scheme["code"]),
            f"grade={grade} passed={verdict['passed']}",
        )
    row = queries.code_row(
        store, "SELECT * FROM rehab_verifications WHERE code = ?", "rehab verification", code
    )
    return {**_dress_verification(row), **verdict, "scheme_status": scheme["status"]}


def collapses_avoided_estimate(
    pre_grade: int, post_grade: int, length_m: float, horizon_years: float
) -> Row:
    """Expected collapses avoided over the horizon, basis stated.

    Expected value only: hazard difference per kilometre-year
    times length in kilometres times years. A post grade no
    better than the pre grade avoids nothing, however long the
    horizon, and the estimate is floored at zero rather than
    reported negative.
    """
    pre_hazard = COLLAPSE_HAZARD_PER_KM_YEAR[pre_grade]
    post_hazard = COLLAPSE_HAZARD_PER_KM_YEAR[post_grade]
    avoided = max(0.0, (pre_hazard - post_hazard) * (length_m / 1000.0) * horizon_years)
    return {
        "collapses_avoided": round(avoided, 4),
        "pre_hazard_per_km_year": pre_hazard,
        "post_hazard_per_km_year": post_hazard,
        "basis": (
            f"hazard grade {pre_grade} {pre_hazard}/km-year less grade {post_grade} "
            f"{post_hazard}/km-year, over {length_m:g} m and {horizon_years:g} years"
        ),
    }


def _dress_benefit(row: Row) -> Row:
    before = float(row["infiltration_before_l_s"])
    after = float(row["infiltration_after_l_s"])
    reduction = before - after
    row["infiltration_reduction_l_s"] = round(reduction, 3)
    row["infiltration_reduction_pct"] = ranking.pct(reduction, before)
    row["infiltration_reduction_m3_year"] = round(reduction * SECONDS_PER_YEAR / 1000.0, 1)
    return row


def list_benefits(store: Store, scheme_code: str) -> list[Row]:
    scheme = rehab_schemes.get_scheme(store, scheme_code)
    rows = store.query_all(
        "SELECT * FROM rehab_benefits WHERE scheme_code = ? ORDER BY measured_on, code",
        (scheme["code"],),
    )
    return [_dress_benefit(row) for row in rows]


def record_benefit(
    store: Store,
    actor: str | None,
    code: str,
    scheme_code: str,
    measured_on: str,
    infiltration_before_l_s: float,
    infiltration_after_l_s: float,
    *,
    horizon_years: float = 25.0,
    basis: str = "",
) -> Row:
    """Track measured infiltration benefit for a verified scheme.

    The collapses-avoided figure is computed from the scheme's
    pre grade and its latest passing verification grade; a
    caller basis is appended to, never replaces, the stated
    hazard basis. Infiltration may rise -- that is reported as
    measured, with a negative reduction.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(measured_on, "measured_on")
    before = specs.require_non_negative(infiltration_before_l_s, "infiltration_before_l_s")
    after = specs.require_non_negative(infiltration_after_l_s, "infiltration_after_l_s")
    horizon = specs.require_positive(horizon_years, "horizon_years")
    if horizon > 100:
        raise invalid("horizon_years", "must not exceed 100")
    with store.transaction():
        scheme = rehab_schemes.get_scheme(store, scheme_code)
        if scheme["status"] != "verified":
            raise conflict("benefit is tracked once the scheme is verified")
        if day.isoformat() < str(scheme["verified_on"]):
            raise invalid("measured_on", "must not precede verification")
        if scheme["pre_condition_grade"] is None:
            raise conflict("scheme has no pre-rehab grade for a collapses estimate")
        passing = [row for row in list_verifications(store, str(scheme["code"])) if row["passed"]]
        post_grade = int(passing[-1]["post_condition_grade"])
        estimate = collapses_avoided_estimate(
            int(scheme["pre_condition_grade"]), post_grade, float(scheme["length_m"]), horizon
        )
        stated_basis = str(estimate["basis"])
        if basis.strip():
            stated_basis = f"{stated_basis}; {specs.optional_text(basis, 'basis')}"
        if store.exists("rehab_benefits", code):
            raise duplicate("rehab benefit", code)
        store.insert_row(
            "rehab_benefits",
            {
                "code": code,
                "scheme_code": scheme["code"],
                "measured_on": day.isoformat(),
                "infiltration_before_l_s": before,
                "infiltration_after_l_s": after,
                "collapses_avoided": estimate["collapses_avoided"],
                "horizon_years": horizon,
                "basis": stated_basis,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "benefit", "rehab_scheme", str(scheme["code"]), code)
    rows = list_benefits(store, str(scheme["code"]))
    return next(row for row in rows if row["code"] == code)


def _benefit_rows(
    store: Store, catchment_code: str | None, programme_code: str | None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    programme = specs.optional_code(programme_code, "programme")
    rows = store.query_all(
        "SELECT b.*, s.pipe_code, s.method, p.catchment_code, ct.plant_code"
        " FROM rehab_benefits b JOIN rehab_schemes s ON s.code = b.scheme_code"
        " JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments ct ON ct.code = p.catchment_code"
        " WHERE (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR s.programme_code = ?)"
        " ORDER BY b.measured_on, b.code",
        (catchment, catchment, programme, programme),
    )
    return [_dress_benefit(row) for row in rows]


def benefit_summary(
    store: Store, catchment_code: str | None = None, programme_code: str | None = None
) -> Row:
    """Latest benefit per scheme, totalled without double counting.

    A scheme measured twice contributes its newest record only;
    summing every measurement would count the same infiltration
    reduction once per visit.
    """
    rows = _benefit_rows(store, catchment_code, programme_code)
    latest: dict[str, Row] = {}
    for row in rows:
        latest[str(row["scheme_code"])] = row
    current = list(latest.values())
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "programme_code": specs.optional_code(programme_code, "programme"),
        "measurements": len(rows),
        "schemes": len(current),
        "infiltration_reduction_l_s": round(
            sum(float(r["infiltration_reduction_l_s"]) for r in current), 3
        ),
        "infiltration_reduction_m3_year": round(
            sum(float(r["infiltration_reduction_m3_year"]) for r in current), 1
        ),
        "collapses_avoided": round(sum(float(r["collapses_avoided"]) for r in current), 4),
        "collapses_basis": "stated grade hazards per km-year; see each record basis",
        "schemes_without_reduction": [
            r["scheme_code"] for r in current if float(r["infiltration_reduction_l_s"]) <= 0
        ],
        "records": current,
        "partial": not current,
    }


def rehab_summary(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Candidates, schemes and benefit for one catchment window."""
    start, end = specs.require_date_range(since, until)
    benefits = benefit_summary(store, catchment_code=catchment_code)
    measured = [row for row in benefits["records"] if start <= str(row["measured_on"]) <= end]
    stages = rehab_schemes.scheme_summary(store, catchment_code)
    return {
        "catchment_code": catchment_code,
        "since": start,
        "until": end,
        "schemes": stages["schemes"],
        "by_status": stages["by_status"],
        "live_estimated_cost_cents": stages["live_estimated_cost_cents"],
        "delivered_actual_cost_cents": stages["delivered_actual_cost_cents"],
        "benefit_schemes_in_window": len(measured),
        "infiltration_reduction_m3_year": round(
            sum(float(r["infiltration_reduction_m3_year"]) for r in measured), 1
        ),
        "collapses_avoided": round(sum(float(r["collapses_avoided"]) for r in measured), 4),
        "without_selected_option": stages["without_selected_option"],
        "partial": stages["partial"] or not measured,
    }


def rehab_trend(store: Store, catchment_code: str) -> Row:
    """Monthly verified schemes and benefit measurements."""
    rows = _benefit_rows(store, catchment_code, None)
    months: dict[str, Row] = {}
    for row in rows:
        month = str(row["measured_on"])[:7]
        entry = months.setdefault(
            month, {"month": month, "measurements": 0, "infiltration_reduction_m3_year": 0.0}
        )
        entry["measurements"] = int(entry["measurements"]) + 1
        entry["infiltration_reduction_m3_year"] = round(
            float(entry["infiltration_reduction_m3_year"])
            + float(row["infiltration_reduction_m3_year"]),
            1,
        )
    return {
        "catchment_code": catchment_code,
        "months": [months[key] for key in sorted(months)],
        "partial": not months,
    }


def rehab_compare(store: Store, since: str, until: str) -> Row:
    """Rank catchments by measured infiltration reduction."""
    start, end = specs.require_date_range(since, until)
    rows = [r for r in _benefit_rows(store, None, None) if start <= str(r["measured_on"]) <= end]
    by_catchment: dict[str, Row] = {}
    for row in rows:
        entry = by_catchment.setdefault(
            str(row["catchment_code"]),
            {
                "catchment_code": row["catchment_code"],
                "plant_code": row["plant_code"],
                "measurements": 0,
                "infiltration_reduction_m3_year": 0.0,
                "collapses_avoided": 0.0,
            },
        )
        entry["measurements"] = int(entry["measurements"]) + 1
        entry["infiltration_reduction_m3_year"] = round(
            float(entry["infiltration_reduction_m3_year"])
            + float(row["infiltration_reduction_m3_year"]),
            1,
        )
        entry["collapses_avoided"] = round(
            float(entry["collapses_avoided"]) + float(row["collapses_avoided"]), 4
        )
    ranked = sorted(
        by_catchment.values(),
        key=lambda r: (-float(r["infiltration_reduction_m3_year"]), str(r["catchment_code"])),
    )
    return {
        "since": start,
        "until": end,
        "catchments": ranked,
        "best_catchment": ranked[0]["catchment_code"] if ranked else None,
        "partial": not ranked,
    }


def rehab_watchlist(
    store: Store, catchment_code: str | None = None, as_of: str | None = None
) -> Row:
    """Schemes stuck between stages or delivered unverified."""
    reference = specs.as_of_day(as_of)
    schemes = rehab_schemes.list_schemes(store, catchment_code=catchment_code)
    entries = []
    for scheme in schemes:
        reasons = []
        if scheme["status"] == "delivered":
            reasons.append("delivered_unverified")
        if scheme["status"] in ("proposed", "approved") and scheme["selected_method"] is None:
            reasons.append("no_selected_option")
        if (
            scheme["status"] == "scheduled"
            and scheme["planned_end_on"]
            and str(scheme["planned_end_on"]) < reference.isoformat()
        ):
            reasons.append("past_planned_end")
        if reasons:
            entries.append(
                {
                    "scheme_code": scheme["code"],
                    "pipe_code": scheme["pipe_code"],
                    "catchment_code": scheme["catchment_code"],
                    "status": scheme["status"],
                    "priority_score": scheme["priority_score"],
                    "reasons": reasons,
                }
            )
    entries.sort(key=lambda e: (-float(e["priority_score"]), str(e["scheme_code"])))
    return {
        "catchment_code": specs.optional_code(catchment_code, "catchment"),
        "as_of": reference.isoformat(),
        "schemes": entries,
        "partial": not schemes,
    }
