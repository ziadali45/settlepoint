"""Sewer network events: pipe inspections and overflow events.

Condition grades run 1 (sound) to 5 (failed or imminent failure). The
next inspection falls due sooner for worse grades; an explicit due
date may be recorded instead when a rehabilitation plan already sets
the timetable.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.network_assets import get_pipe
from settlepoint.store import Store, require_actor

# Days until the next inspection is due, by condition grade.
_REINSPECTION_DAYS = {1: 1825, 2: 1095, 3: 365, 4: 182, 5: 90}


def create_inspection(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    inspected_on: str,
    method: str,
    condition_grade: int,
    inspector: str,
    defects: str = "",
    next_due_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    method = specs.require_choice(method, specs.INSPECTION_METHODS, "method")
    inspector = specs.require_text(inspector, "inspector")
    inspected = specs.parse_date(inspected_on, "inspected_on")
    if isinstance(condition_grade, bool) or not isinstance(condition_grade, int):
        raise invalid("condition_grade", "must be a whole number from 1 to 5")
    if condition_grade not in _REINSPECTION_DAYS:
        raise invalid("condition_grade", "must be between 1 and 5")
    if next_due_on:
        due = specs.parse_date(next_due_on, "next_due_on")
        if due <= inspected:
            raise invalid("next_due_on", "must be after inspected_on")
    else:
        due = inspected + timedelta(days=_REINSPECTION_DAYS[condition_grade])
    defects = defects.strip()
    if len(defects) > 2000:
        raise invalid("defects", "must be at most 2000 characters")
    with store.transaction():
        pipe = get_pipe(store, pipe_code)
        if store.exists("pipe_inspections", code):
            raise duplicate("inspection", code)
        store.execute(
            "INSERT INTO pipe_inspections"
            " (code, pipe_code, inspected_on, method, condition_grade, defects,"
            "  inspector, next_due_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                pipe["code"],
                inspected.isoformat(),
                method,
                condition_grade,
                defects,
                inspector,
                due.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor, "create", "pipe_inspection", code, f"pipe={pipe['code']} grade={condition_grade}"
        )
    return get_inspection(store, code)


def get_inspection(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("pipe_inspections", "inspection", code)


def list_inspections(
    store: Store, pipe_code: str | None = None, min_grade: int | None = None
) -> list[dict[str, Any]]:
    if min_grade is not None and not 1 <= min_grade <= 5:
        raise invalid("min_grade", "must be between 1 and 5")
    pipe = specs.require_code(pipe_code, "pipe") if pipe_code else None
    return store.query_all(
        "SELECT * FROM pipe_inspections"
        " WHERE (? IS NULL OR pipe_code = ?) AND (? IS NULL OR condition_grade >= ?)"
        " ORDER BY inspected_on DESC, code DESC",
        (pipe, pipe, min_grade, min_grade),
    )


def inspections_due(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    """In-service pipes whose latest inspection is due, or never done."""
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    return store.query_all(
        "SELECT p.code AS pipe_code, p.catchment_code, p.material, p.diameter_mm,"
        " i.code AS inspection_code, i.inspected_on, i.condition_grade, i.next_due_on"
        " FROM pipe_segments p"
        " LEFT JOIN pipe_inspections i ON i.code = ("
        "   SELECT code FROM pipe_inspections WHERE pipe_code = p.code"
        "   ORDER BY inspected_on DESC, code DESC LIMIT 1)"
        " WHERE p.status = 'in_service'"
        "   AND (i.code IS NULL OR i.next_due_on <= ?)"
        " ORDER BY i.next_due_on IS NOT NULL, i.next_due_on, p.code",
        (day.isoformat(),),
    )


def condition_summary(store: Store, catchment_code: str | None = None) -> dict[str, Any]:
    """Latest-grade distribution and uninspected length, by catchment."""
    catchment = specs.require_code(catchment_code, "catchment") if catchment_code else None
    rows = store.query_all(
        "SELECT i.condition_grade AS grade, COUNT(*) AS pipes,"
        " COALESCE(SUM(p.length_m), 0) AS length_m"
        " FROM pipe_segments p"
        " JOIN pipe_inspections i ON i.code = ("
        "   SELECT code FROM pipe_inspections WHERE pipe_code = p.code"
        "   ORDER BY inspected_on DESC, code DESC LIMIT 1)"
        " WHERE (? IS NULL OR p.catchment_code = ?)"
        " GROUP BY i.condition_grade ORDER BY i.condition_grade",
        (catchment, catchment),
    )
    uninspected = store.query_one(
        "SELECT COUNT(*) AS pipes, COALESCE(SUM(p.length_m), 0) AS length_m"
        " FROM pipe_segments p"
        " WHERE (? IS NULL OR p.catchment_code = ?)"
        " AND NOT EXISTS (SELECT 1 FROM pipe_inspections i WHERE i.pipe_code = p.code)",
        (catchment, catchment),
    )
    assert uninspected is not None
    poor = sum(int(row["pipes"]) for row in rows if int(row["grade"]) >= 4)
    return {
        "catchment_code": catchment,
        "by_grade": rows,
        "poor_condition_pipes": poor,
        "uninspected_pipes": int(uninspected["pipes"]),
        "uninspected_length_m": float(uninspected["length_m"]),
    }
