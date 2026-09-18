"""Discharge permits and permit limits."""

from __future__ import annotations

from typing import Any

from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.specs import (
    AVERAGING_PERIODS,
    PERMIT_STATUSES,
    check_parameter_unit,
    format_datetime,
    now_utc,
    parse_date,
    require_choice,
    require_code,
    require_non_negative,
    require_text,
)
from settlepoint.store import Store, require_actor


def create_permit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    authority: str,
    issued_on: str,
    expires_on: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = require_code(code)
    authority = require_text(authority, "authority")
    issued = parse_date(issued_on, "issued_on")
    expires = parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise invalid("expires_on", "must be after issued_on")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("permits", code):
            raise duplicate("permit", code)
        store.execute(
            "INSERT INTO permits (code, plant_code, authority, issued_on, expires_on,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                authority,
                issued.isoformat(),
                expires.isoformat(),
                format_datetime(now_utc()),
            ),
        )
        store.audit(actor, "create", "permit", code, f"plant={plant['code']}")
    return get_permit(store, code)


def get_permit(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("permits", "permit", code)


def list_permits(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_plant_status(
        "permits", "expires_on, code", plant_code, status, PERMIT_STATUSES
    )


def set_permit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = require_choice(status, PERMIT_STATUSES, "status")
    with store.transaction():
        permit = get_permit(store, code)
        store.execute("UPDATE permits SET status = ? WHERE code = ?", (status, permit["code"]))
        store.audit(actor, "status", "permit", str(permit["code"]), f"{permit['status']}->{status}")
    return get_permit(store, code)


def add_permit_limit(
    store: Store,
    actor: str | None,
    permit_code: str,
    parameter: str,
    limit_value: float,
    unit: str,
    averaging: str = "daily",
) -> dict[str, Any]:
    actor = require_actor(actor)
    parameter, unit = check_parameter_unit(parameter, unit)
    limit = require_non_negative(limit_value, "limit_value")
    averaging = require_choice(averaging, AVERAGING_PERIODS, "averaging")
    if parameter == "ph" and limit > 14:
        raise invalid("limit_value", "pH limit cannot exceed 14")
    with store.transaction():
        permit = get_permit(store, permit_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM permit_limits WHERE permit_code = ?"
            " AND parameter = ? AND averaging = ?",
            (permit["code"], parameter, averaging),
        )
        if existing is not None:
            raise duplicate("permit limit", f"{permit['code']}/{parameter}/{averaging}")
        store.execute(
            "INSERT INTO permit_limits (permit_code, parameter, limit_value, unit, averaging)"
            " VALUES (?, ?, ?, ?, ?)",
            (permit["code"], parameter, limit, unit, averaging),
        )
        store.audit(
            actor, "limit_add", "permit", str(permit["code"]), f"{parameter}<={limit} {unit}"
        )
    return {
        "permit_code": permit["code"],
        "parameter": parameter,
        "limit_value": limit,
        "unit": unit,
        "averaging": averaging,
    }


def list_permit_limits(store: Store, permit_code: str) -> list[dict[str, Any]]:
    permit = get_permit(store, permit_code)
    return store.query_all(
        "SELECT * FROM permit_limits WHERE permit_code = ? ORDER BY parameter, averaging",
        (permit["code"],),
    )
