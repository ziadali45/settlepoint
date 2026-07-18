"""Persisted trade-effluent charges: draft, invoice, void, totals.

Tariffs and period pricing stay in ``charging``; this module owns
the charge lifecycle once an estimate is persisted as a draft.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor


def create_charge(
    store: Store,
    actor: str | None,
    code: str,
    consent_code: str,
    period_start: str,
    period_end: str,
) -> dict[str, Any]:
    """Persist an estimate as a draft charge; one per consent period."""
    from settlepoint.charging import estimate_charge

    actor = require_actor(actor)
    code = specs.require_code(code)
    estimate = estimate_charge(store, consent_code, period_start, period_end)
    with store.transaction():
        if store.exists("consent_charges", code):
            raise duplicate("consent charge", code)
        clash = store.query_one(
            "SELECT code FROM consent_charges WHERE consent_code = ?"
            " AND period_start = ? AND period_end = ?",
            (estimate["consent_code"], estimate["period_start"], estimate["period_end"]),
        )
        if clash is not None:
            raise duplicate("consent charge period", str(clash["code"]))
        store.execute(
            "INSERT INTO consent_charges (code, consent_code, period_start, period_end,"
            " volume_m3, bod_kg, ss_kg, fixed_cents, variable_cents, surcharge_cents,"
            " total_cents, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
            (
                code,
                estimate["consent_code"],
                estimate["period_start"],
                estimate["period_end"],
                estimate["volume_m3"],
                estimate["bod_kg"],
                estimate["ss_kg"],
                estimate["fixed_cents"],
                estimate["variable_cents"],
                estimate["surcharge_cents"],
                estimate["total_cents"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "charge_create",
            "trade_consent",
            str(estimate["consent_code"]),
            f"{code} total_cents={estimate['total_cents']}",
        )
    charge = get_charge(store, code)
    charge["estimate"] = estimate
    return charge


def get_charge(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("consent_charges", "consent charge", code)
    row["total"] = specs.format_money(int(row["total_cents"]))
    return row


def list_charges(
    store: Store, consent_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "consent_code", consent_code, "consent", status, specs.CHARGE_STATUSES
    )
    rows = store.list_rows("consent_charges", "period_start, code", filters)
    for row in rows:
        row["total"] = specs.format_money(int(row["total_cents"]))
    return rows
