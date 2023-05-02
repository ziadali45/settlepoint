"""Operator certifications and expiry tracking.

A certification qualifies one operator for one kind of work until it
expires. The roster question — who may legally do this work today —
is answered from expiry dates, not from memory.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.people import get_operator
from settlepoint.store import Store, require_actor


def create_certification(
    store: Store,
    actor: str | None,
    code: str,
    operator_code: str,
    kind: str,
    issued_on: str,
    expires_on: str,
    issuer: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.CERTIFICATION_KINDS, "kind")
    issued = specs.parse_date(issued_on, "issued_on")
    expires = specs.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise invalid("expires_on", "must be after issued_on")
    issuer = issuer.strip()
    if len(issuer) > 200:
        raise invalid("issuer", "must be at most 200 characters")
    with store.transaction():
        operator = get_operator(store, operator_code)
        if store.exists("operator_certifications", code):
            raise duplicate("certification", code)
        store.execute(
            "INSERT INTO operator_certifications (code, operator_code, kind, issuer,"
            " issued_on, expires_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                operator["code"],
                kind,
                issuer,
                issued.isoformat(),
                expires.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "certification", code, f"operator={operator['code']}")
    return get_certification(store, code)


def get_certification(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("operator_certifications", "certification", code)


def list_certifications(
    store: Store, operator_code: str | None = None, kind: str | None = None
) -> list[dict[str, Any]]:
    kind = specs.optional_choice(kind, specs.CERTIFICATION_KINDS, "kind")
    operator = specs.optional_code(operator_code, "operator")
    return store.query_all(
        "SELECT c.*, o.name AS operator_name FROM operator_certifications c"
        " JOIN operators o ON o.code = c.operator_code"
        " WHERE (? IS NULL OR c.operator_code = ?) AND (? IS NULL OR c.kind = ?)"
        " ORDER BY c.expires_on, c.code",
        (operator, operator, kind, kind),
    )


def certifications_expiring(
    store: Store, within_days: int = 90, as_of: str | None = None
) -> list[dict[str, Any]]:
    """Certifications expired or expiring soon, soonest first.

    Already-expired rows are included with negative days_left: a lapsed
    certification is the urgent case, not one to filter away.
    """
    if within_days < 0 or within_days > 3650:
        raise invalid("within_days", "must be between 0 and 3650")
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    return store.query_all(
        "SELECT c.*, o.name AS operator_name, o.active AS operator_active,"
        " CAST(julianday(c.expires_on) - julianday(?) AS INTEGER) AS days_left"
        " FROM operator_certifications c JOIN operators o ON o.code = c.operator_code"
        " WHERE c.expires_on <= date(?, '+' || ? || ' days')"
        " ORDER BY c.expires_on, c.code",
        (day.isoformat(), day.isoformat(), within_days),
    )


def qualified_operators(
    store: Store, kind: str, on_date: str | None = None
) -> list[dict[str, Any]]:
    """Active operators holding a current certification of one kind."""
    kind = specs.require_choice(kind, specs.CERTIFICATION_KINDS, "kind")
    day = specs.parse_date(on_date, "on_date") if on_date else specs.now_utc().date()
    return store.query_all(
        "SELECT o.code AS operator_code, o.name, o.licence_level,"
        " c.code AS certification_code, c.expires_on"
        " FROM operator_certifications c JOIN operators o ON o.code = c.operator_code"
        " WHERE c.kind = ? AND o.active = 1"
        "   AND c.issued_on <= ? AND c.expires_on >= ?"
        " ORDER BY c.expires_on, o.code",
        (kind, day.isoformat(), day.isoformat()),
    )
