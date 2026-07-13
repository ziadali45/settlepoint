"""Operator training reporting: coverage, transcripts and seats.

Course and enrolment recording lives in ``training``; every
figure here is derived from those records as of a stated day,
so a later enrolment never restates an earlier report.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import ranking, specs, training
from settlepoint.people import get_operator
from settlepoint.store import Store


def training_summary(store: Store, as_of: str | None = None) -> dict[str, Any]:
    """Pass rate, mean score and required-course coverage."""
    day = specs.as_of_day(as_of)
    enrolments = training.list_enrolments(store)
    by_status = {
        s: sum(1 for r in enrolments if r["status"] == s) for s in specs.ENROLMENT_STATUSES
    }
    scores = [float(row["score_pct"]) for row in enrolments if row["score_pct"] is not None]
    matrix = training.competency_matrix(store, as_of=day.isoformat())
    decided = by_status["passed"] + by_status["failed"]
    return {
        "as_of": day.isoformat(),
        "courses": len(training.list_courses(store)),
        "enrolments": len(enrolments),
        "by_status": by_status,
        "pass_rate_pct": ranking.pct(by_status["passed"], decided),
        "mean_score_pct": ranking.mean(scores, 1),
        "pass_mark_pct": training.PASS_MARK_PCT,
        "coverage_pct": matrix["coverage_pct"],
        "gaps": matrix["gaps"],
        "partial": matrix["partial"] or decided == 0,
    }


def operator_transcript(
    store: Store, operator_code: str, as_of: str | None = None
) -> dict[str, Any]:
    """One operator's record: enrolments, hours and open gaps."""
    day = specs.as_of_day(as_of)
    operator = get_operator(store, operator_code)
    enrolments = training.list_enrolments(store, operator_code=str(operator["code"]))
    durations = {str(c["code"]): float(c["duration_hours"]) for c in training.list_courses(store)}
    hours = sum(
        durations[str(r["course_code"])]
        for r in enrolments
        if r["status"] in ("attended", "passed", "failed")
    )
    licence = operator["licence_level"]
    required = [
        c for c in training.list_courses(store) if c["required_for_role"] in ("all", licence)
    ]
    cells = [training._cell(store, str(operator["code"]), c, day) for c in required]
    return {
        "operator_code": operator["code"],
        "name": operator["name"],
        "licence_level": operator["licence_level"],
        "as_of": day.isoformat(),
        "enrolments": enrolments,
        "cells": cells,
        "partial": False,
        "passed": sum(1 for row in enrolments if row["status"] == "passed"),
        "hours_completed": round(hours, 2),
        "gaps": sum(1 for cell in cells if cell["state"] != "current"),
    }


def training_needs_forecast(
    store: Store, within_days: int = 180, as_of: str | None = None
) -> dict[str, Any]:
    """Seats to book: gaps now plus passes expiring in the horizon."""
    day = specs.as_of_day(as_of)
    horizon = specs.require_within_days(within_days)
    deadline = (day + timedelta(days=horizon)).isoformat()
    matrix = training.competency_matrix(store, as_of=day.isoformat())
    needs: dict[str, int] = {}
    for row in matrix["operators"]:
        for cell in row["cells"]:
            if cell["state"] != "current" or str(cell["expires_on"]) <= deadline:
                needs[str(cell["course_code"])] = needs.get(str(cell["course_code"]), 0) + 1
    courses = {str(c["code"]): c for c in training.list_courses(store)}
    plan = [
        {
            "course_code": code,
            "seats": seats,
            "duration_hours": courses[code]["duration_hours"],
            "total_hours": round(seats * float(courses[code]["duration_hours"]), 2),
        }
        for code, seats in sorted(needs.items())
    ]
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "needs": plan,
        "total_seats": sum(int(item["seats"]) for item in plan),
        "total_hours": round(sum(float(item["total_hours"]) for item in plan), 2),
        "partial": matrix["partial"],
    }
