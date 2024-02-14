"""Operator training records and the competency matrix.

A course states how long a pass stays valid and which licence
level must hold it; an enrolment is one operator booked onto one
course. Attendance scored at or above the pass mark earns an
expiry from the course validity, so who is current, expired or missing
is answered from dates, not from memory."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.people import get_operator
from settlepoint.store import Store, require_actor

PASS_MARK_PCT = 70.0
REQUIRED_ROLES = (*specs.LICENCE_LEVELS, "all")


def _add_months(day: date, months: int) -> date:
    """Calendar months after ``day``, clamping to the month end."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def _whole(value: int, field: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise invalid(field, f"must be a whole number between 1 and {maximum}")
    return value


def create_course(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    kind: str,
    duration_hours: float,
    validity_months: int,
    *,
    provider: str = "",
    required_for_role: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.TRAINING_COURSE_KINDS, "kind")
    duration = specs.require_positive(duration_hours, "duration_hours")
    if duration > 200.0:
        raise invalid("duration_hours", "must be at most 200")
    validity = _whole(validity_months, "validity_months", 120)
    role = (
        specs.require_choice(required_for_role, REQUIRED_ROLES, "required_for_role")
        if required_for_role
        else ""
    )
    with store.transaction():
        if store.exists("training_courses", code):
            raise duplicate("training course", code)
        store.execute(
            "INSERT INTO training_courses (code, name, kind, provider,"
            " duration_hours, validity_months, required_for_role, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                name,
                kind,
                provider.strip(),
                duration,
                validity,
                role,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "training_course", code, kind)
    return get_course(store, code)


def get_course(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("training_courses", "training course", code)


def list_courses(
    store: Store, kind: str | None = None, required_for_role: str | None = None
) -> list[dict[str, Any]]:
    return store.list_rows(
        "training_courses",
        "code",
        {
            "kind": specs.optional_choice(kind, specs.TRAINING_COURSE_KINDS, "kind"),
            "required_for_role": specs.optional_choice(
                required_for_role, REQUIRED_ROLES, "required_for_role"
            ),
        },
    )


def get_enrolment(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("training_enrolments", "training enrolment", code)


def enrol(
    store: Store, actor: str | None, code: str, course_code: str, operator_code: str, booked_on: str
) -> dict[str, Any]:
    """Book an operator; a live enrolment on the course refuses.

    Live means booked or attended, or a pass still in date on the
    booking day, so refresher bookings wait until the pass lapses.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    booked = specs.parse_date(booked_on, "booked_on")
    with store.transaction():
        course = get_course(store, course_code)
        operator = get_operator(store, operator_code)
        if not operator["active"]:
            raise conflict(f"operator {operator['code']} is inactive")
        if store.exists("training_enrolments", code):
            raise duplicate("training enrolment", code)
        live = store.query_one(
            "SELECT code FROM training_enrolments WHERE course_code = ?"
            " AND operator_code = ? AND (status IN ('booked', 'attended')"
            " OR (status = 'passed' AND expires_on >= ?)) ORDER BY code LIMIT 1",
            (course["code"], operator["code"], booked.isoformat()),
        )
        if live is not None:
            raise conflict(
                f"operator {operator['code']} already has live enrolment"
                f" {live['code']} on course {course['code']}"
            )
        store.execute(
            "INSERT INTO training_enrolments (code, course_code, operator_code,"
            " booked_on, status, created_at) VALUES (?, ?, ?, ?, 'booked', ?)",
            (
                code,
                course["code"],
                operator["code"],
                booked.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "enrol", "training_enrolment", code, str(operator["code"]))
    return get_enrolment(store, code)


def record_attendance(
    store: Store, actor: str | None, code: str, attended_on: str, score_pct: float | None = None
) -> dict[str, Any]:
    """Record attendance; a score decides pass or fail at 70%.

    Without a score the enrolment is simply attended and earns no
    expiry. A pass expires ``validity_months`` calendar months
    after attendance; a fail may be rebooked straight away.
    """
    actor = require_actor(actor)
    attended = specs.parse_date(attended_on, "attended_on")
    score = None
    if score_pct is not None:
        score = specs.require_non_negative(score_pct, "score_pct")
        if score > 100.0:
            raise invalid("score_pct", "must be at most 100")
    with store.transaction():
        enrolment = get_enrolment(store, code)
        if enrolment["status"] != "booked":
            raise conflict(f"enrolment {enrolment['code']} is {enrolment['status']}")
        if attended < specs.parse_date(str(enrolment["booked_on"]), "booked_on"):
            raise invalid("attended_on", "must not precede booked_on")
        course = get_course(store, str(enrolment["course_code"]))
        if score is None:
            status, expires = "attended", None
        elif score >= PASS_MARK_PCT:
            status = "passed"
            expires = _add_months(attended, int(course["validity_months"])).isoformat()
        else:
            status, expires = "failed", None
        store.execute(
            "UPDATE training_enrolments SET attended_on = ?, score_pct = ?,"
            " status = ?, expires_on = ? WHERE code = ?",
            (attended.isoformat(), score, status, expires, enrolment["code"]),
        )
        store.audit(actor, "attendance", "training_enrolment", str(enrolment["code"]), status)
    return {**get_enrolment(store, code), "pass_mark_pct": PASS_MARK_PCT}


def cancel_enrolment(store: Store, actor: str | None, code: str) -> dict[str, Any]:
    actor = require_actor(actor)
    with store.transaction():
        enrolment = get_enrolment(store, code)
        if enrolment["status"] != "booked":
            raise conflict(f"only a booked enrolment can be cancelled, not {enrolment['status']}")
        store.execute(
            "UPDATE training_enrolments SET status = 'cancelled' WHERE code = ?",
            (enrolment["code"],),
        )
        store.audit(actor, "cancel", "training_enrolment", str(enrolment["code"]))
    return get_enrolment(store, code)


def list_enrolments(
    store: Store,
    course_code: str | None = None,
    operator_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    course = specs.optional_code(course_code, "course")
    operator = specs.optional_code(operator_code, "operator")
    state = specs.optional_choice(status, specs.ENROLMENT_STATUSES, "status")
    return store.query_all(
        "SELECT e.*, c.name AS course_name, o.name AS operator_name"
        " FROM training_enrolments e"
        " JOIN training_courses c ON c.code = e.course_code"
        " JOIN operators o ON o.code = e.operator_code"
        " WHERE (? IS NULL OR e.course_code = ?)"
        " AND (? IS NULL OR e.operator_code = ?)"
        " AND (? IS NULL OR e.status = ?)"
        " ORDER BY e.booked_on, e.code",
        (course, course, operator, operator, state, state),
    )
