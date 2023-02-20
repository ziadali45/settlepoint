"""Operators and shift rostering with overlap and rest rules."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

MAX_SHIFT_HOURS = 16.0
MIN_REST_HOURS = 8.0


def create_operator(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    licence_level: str = "operator",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    licence_level = specs.require_choice(licence_level, specs.LICENCE_LEVELS, "licence_level")
    with store.transaction():
        if store.exists("operators", code):
            raise duplicate("operator", code)
        store.execute(
            "INSERT INTO operators (code, name, licence_level, active, created_at)"
            " VALUES (?, ?, ?, 1, ?)",
            (code, name, licence_level, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "operator", code, name)
    return get_operator(store, code)


def get_operator(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM operators WHERE code = ?", (code,))
    if row is None:
        raise not_found("operator", code)
    return row


def list_operators(store: Store, active_only: bool = False) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT * FROM operators WHERE (? = 0 OR active = 1) ORDER BY code",
        (1 if active_only else 0,),
    )


def set_operator_active(store: Store, actor: str | None, code: str, active: bool) -> dict[str, Any]:
    actor = require_actor(actor)
    with store.transaction():
        operator = get_operator(store, code)
        store.execute(
            "UPDATE operators SET active = ? WHERE code = ?",
            (1 if active else 0, operator["code"]),
        )
        store.audit(actor, "active" if active else "deactivate", "operator", str(operator["code"]))
    return get_operator(store, code)


def create_shift(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    operator_code: str,
    starts_at: str,
    ends_at: str,
    role: str = "operator",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    role = specs.require_choice(role, specs.SHIFT_ROLES, "role")
    starts = specs.parse_datetime(starts_at, "starts_at")
    ends = specs.parse_datetime(ends_at, "ends_at")
    if ends <= starts:
        raise invalid("ends_at", "must be after starts_at")
    hours = (ends - starts).total_seconds() / 3600.0
    if hours > MAX_SHIFT_HOURS:
        raise invalid("ends_at", f"shift exceeds {MAX_SHIFT_HOURS:.0f} hours")
    with store.transaction():
        plant = get_plant(store, plant_code)
        operator = get_operator(store, operator_code)
        if not operator["active"]:
            raise conflict(f"operator {operator['code']} is inactive")
        if store.exists("shifts", code):
            raise duplicate("shift", code)
        # Overlap and rest are checked against the operator's neighbouring
        # shifts inside the write lock, so concurrent rosters cannot race.
        neighbours = store.query_all(
            "SELECT code, starts_at, ends_at FROM shifts WHERE operator_code = ?"
            " AND starts_at < ? AND ends_at > ? ORDER BY starts_at",
            (
                operator["code"],
                specs.format_datetime(ends + timedelta(hours=MIN_REST_HOURS)),
                specs.format_datetime(starts - timedelta(hours=MIN_REST_HOURS)),
            ),
        )
        for other in neighbours:
            other_start = specs.parse_datetime(str(other["starts_at"]), "starts_at")
            other_end = specs.parse_datetime(str(other["ends_at"]), "ends_at")
            if starts < other_end and other_start < ends:
                raise conflict(
                    f"operator {operator['code']} already rostered on shift {other['code']}"
                )
            gap_hours = (
                max(
                    (starts - other_end).total_seconds(),
                    (other_start - ends).total_seconds(),
                )
                / 3600.0
            )
            if gap_hours < MIN_REST_HOURS:
                raise conflict(
                    f"operator {operator['code']} needs {MIN_REST_HOURS:.0f}h rest"
                    f" around shift {other['code']}"
                )
        store.execute(
            "INSERT INTO shifts (code, plant_code, operator_code, role, starts_at,"
            " ends_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                operator["code"],
                role,
                specs.format_datetime(starts),
                specs.format_datetime(ends),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "shift", code, f"{operator['code']}@{plant['code']}")
    return get_shift(store, code)


def get_shift(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM shifts WHERE code = ?", (code,))
    if row is None:
        raise not_found("shift", code)
    return row


def list_shifts(
    store: Store,
    plant_code: str | None = None,
    operator_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    operator = specs.require_code(operator_code, "operator") if operator_code else None
    since_text = specs.format_datetime(specs.parse_datetime(since, "since")) if since else None
    until_text = specs.format_datetime(specs.parse_datetime(until, "until")) if until else None
    return store.query_all(
        "SELECT *, ROUND((julianday(ends_at) - julianday(starts_at)) * 24, 2) AS hours"
        " FROM shifts WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR operator_code = ?)"
        " AND (? IS NULL OR ends_at > ?) AND (? IS NULL OR starts_at < ?)"
        " ORDER BY starts_at, code",
        (plant, plant, operator, operator, since_text, since_text, until_text, until_text),
    )


def shift_coverage(store: Store, plant_code: str, on_date: str) -> dict[str, Any]:
    """Rostered hours and headcount covering one calendar day (UTC)."""
    plant = get_plant(store, plant_code)
    day = specs.parse_date(on_date, "on_date")
    rows = store.query_all(
        "SELECT role, COUNT(*) AS shifts, COUNT(DISTINCT operator_code) AS operators,"
        " ROUND(SUM((julianday(ends_at) - julianday(starts_at)) * 24), 2) AS hours"
        " FROM shifts WHERE plant_code = ? AND date(starts_at) <= ?"
        "   AND date(ends_at) >= ? GROUP BY role ORDER BY role",
        (plant["code"], day.isoformat(), day.isoformat()),
    )
    return {
        "plant_code": plant["code"],
        "date": day.isoformat(),
        "by_role": rows,
        "total_shifts": sum(int(r["shifts"]) for r in rows),
        "total_hours": round(sum(float(r["hours"] or 0) for r in rows), 2),
    }
