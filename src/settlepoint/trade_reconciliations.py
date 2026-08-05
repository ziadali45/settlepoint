"""Estimated-versus-actual charge reconciliation.

Reconciliation freezes what a charge assumed against what the
discharge record now says for the same period: the actual side
re-prices the period from the current discharge and strength
record at the current tariff, so late discharges and resamples
show up as variance rather than silently rewriting the bill.
Adjustment notes against a charge stay in ``trade_adjustments``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import charging, charging_charges, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
RECONCILIATION_STATUSES = ("open", "accepted", "disputed", "closed")
RECONCILIATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("accepted", "disputed"),
    "accepted": ("closed",),
    "disputed": ("accepted", "closed"),
    "closed": (),
}


def _variance_pct(estimated: float, actual: float) -> float | None:
    if estimated == 0:
        return None if actual else 0.0
    return round(100.0 * (actual - estimated) / estimated, 2)


def _dress_reconciliation(row: Row) -> Row:
    row["volume_variance_m3"] = round(
        float(row["actual_volume_m3"]) - float(row["estimated_volume_m3"]), 3
    )
    row["volume_variance_pct"] = _variance_pct(
        float(row["estimated_volume_m3"]), float(row["actual_volume_m3"])
    )
    row["bod_variance_pct"] = _variance_pct(
        float(row["estimated_bod_kg"]), float(row["actual_bod_kg"])
    )
    row["ss_variance_pct"] = _variance_pct(
        float(row["estimated_ss_kg"]), float(row["actual_ss_kg"])
    )
    row["variance"] = specs.format_money(int(row["variance_cents"]))
    row["partial"] = bool(row["actual_partial"])
    return row


def create_reconciliation(store: Store, actor: str | None, code: str, charge_code: str) -> Row:
    """Freeze estimated (the charge) against actual (today's record).

    The actual side re-prices the charge period from the current
    discharge and strength record at the current tariff, so late
    discharges and resamples show up as variance rather than
    silently rewriting the original bill.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        charge = charging_charges.get_charge(store, charge_code)
        if charge["status"] == "void":
            raise invalid("charge", "a void charge has nothing to reconcile")
        if store.exists("charge_reconciliations", code):
            raise duplicate("charge reconciliation", code)
        clash = store.query_one(
            "SELECT code FROM charge_reconciliations WHERE charge_code = ?", (charge["code"],)
        )
        if clash is not None:
            raise duplicate("charge reconciliation for charge", str(clash["code"]))
        actual = charging.estimate_charge(
            store,
            str(charge["consent_code"]),
            str(charge["period_start"]),
            str(charge["period_end"]),
        )
        store.execute(
            "INSERT INTO charge_reconciliations (code, charge_code, consent_code,"
            " period_start, period_end, estimated_volume_m3, actual_volume_m3,"
            " estimated_bod_kg, actual_bod_kg, estimated_ss_kg, actual_ss_kg,"
            " estimated_cents, actual_cents, variance_cents, actual_partial,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
            " 'open', ?)",
            (
                code,
                charge["code"],
                charge["consent_code"],
                charge["period_start"],
                charge["period_end"],
                charge["volume_m3"],
                actual["volume_m3"],
                charge["bod_kg"],
                actual["bod_kg"],
                charge["ss_kg"],
                actual["ss_kg"],
                charge["total_cents"],
                actual["total_cents"],
                int(actual["total_cents"]) - int(charge["total_cents"]),
                1 if actual["partial"] else 0,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "reconciliation_create",
            "trade_consent",
            str(charge["consent_code"]),
            f"{code} on {charge['code']}"
            f" variance_cents={int(actual['total_cents']) - int(charge['total_cents'])}",
        )
    return get_reconciliation(store, code)


def get_reconciliation(store: Store, code: str) -> Row:
    return _dress_reconciliation(
        store.fetch_code("charge_reconciliations", "charge reconciliation", code)
    )


def list_reconciliations(
    store: Store, consent_code: str | None = None, status: str | None = None
) -> list[Row]:
    filters = specs.code_status_filters(
        "consent_code", consent_code, "consent", status, RECONCILIATION_STATUSES
    )
    rows = store.list_rows("charge_reconciliations", "period_start, code", filters)
    return [_dress_reconciliation(row) for row in rows]


def transition_reconciliation(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    status = specs.require_choice(status, RECONCILIATION_STATUSES, "status")
    with store.transaction():
        row = get_reconciliation(store, code)
        specs.require_transition(
            "charge reconciliation", RECONCILIATION_TRANSITIONS, str(row["status"]), status
        )
        store.execute(
            "UPDATE charge_reconciliations SET status = ? WHERE code = ?", (status, row["code"])
        )
        store.audit(
            actor,
            "reconciliation_transition",
            "trade_consent",
            str(row["consent_code"]),
            f"{row['code']} {row['status']}->{status}",
        )
    return get_reconciliation(store, code)
