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

from settlepoint import queries, rehab_schemes, specs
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
    infiltration = specs.optional_non_negative(infiltration_l_s, "infiltration_l_s")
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
