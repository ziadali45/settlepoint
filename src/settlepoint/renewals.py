"""Permit renewal workflow and expiry tracking.

A renewal is drafted, submitted, then approved or rejected. Approval
is the only path that moves a permit's expiry date, and it does so in
the same transaction as the decision, so the permit and its renewal
history can never disagree.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.compliance import get_permit
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

_RENEWAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("submitted", "withdrawn"),
    "submitted": ("approved", "rejected", "withdrawn"),
    "approved": (),
    "rejected": (),
    "withdrawn": (),
}


def create_renewal(
    store: Store, actor: str | None, code: str, permit_code: str, requested_expires_on: str
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    requested = specs.parse_date(requested_expires_on, "requested_expires_on")
    with store.transaction():
        permit = get_permit(store, permit_code)
        if requested.isoformat() <= str(permit["expires_on"]):
            raise invalid("requested_expires_on", "must extend beyond the current expiry")
        open_renewal = store.query_one(
            "SELECT code FROM permit_renewals WHERE permit_code = ?"
            " AND status IN ('draft', 'submitted')",
            (permit["code"],),
        )
        if open_renewal is not None:
            raise conflict(
                f"permit {permit['code']} already has open renewal {open_renewal['code']}"
            )
        if store.exists("permit_renewals", code):
            raise duplicate("permit renewal", code)
        store.execute(
            "INSERT INTO permit_renewals (code, permit_code, status, requested_expires_on,"
            " created_at) VALUES (?, ?, 'draft', ?, ?)",
            (code, permit["code"], requested.isoformat(), specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "permit_renewal", code, f"permit={permit['code']}")
    return get_renewal(store, code)


def get_renewal(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("permit_renewals", "permit renewal", code)


def list_renewals(
    store: Store, permit_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    status = specs.optional_choice(status, specs.RENEWAL_STATUSES, "status")
    permit = specs.optional_code(permit_code, "permit")
    return store.query_all(
        "SELECT r.*, p.plant_code, p.expires_on AS current_expires_on"
        " FROM permit_renewals r JOIN permits p ON p.code = r.permit_code"
        " WHERE (? IS NULL OR r.permit_code = ?) AND (? IS NULL OR r.status = ?)"
        " ORDER BY r.created_at, r.code",
        (permit, permit, status, status),
    )
