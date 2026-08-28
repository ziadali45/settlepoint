"""Discharge permits, samples, lab results, and compliance evaluation."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.compliance_samples import add_result as add_result
from settlepoint.compliance_samples import compliance_check as compliance_check
from settlepoint.compliance_samples import create_sample as create_sample
from settlepoint.compliance_samples import get_sample as get_sample
from settlepoint.compliance_samples import list_results as list_results
from settlepoint.compliance_samples import list_samples as list_samples
from settlepoint.compliance_samples import removal_efficiency as removal_efficiency
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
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
    code = specs.require_code(code)
    authority = specs.require_text(authority, "authority")
    issued = specs.parse_date(issued_on, "issued_on")
    expires = specs.parse_date(expires_on, "expires_on")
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
                specs.format_datetime(specs.now_utc()),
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
        "permits", "expires_on, code", plant_code, status, specs.PERMIT_STATUSES
    )


def set_permit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.PERMIT_STATUSES, "status")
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
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    limit = specs.require_non_negative(limit_value, "limit_value")
    averaging = specs.require_choice(averaging, specs.AVERAGING_PERIODS, "averaging")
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
