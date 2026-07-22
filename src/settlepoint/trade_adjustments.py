"""Charge adjustment notes and estimated-versus-actual reconciliation.

A persisted charge is never edited after the fact. When a meter
is found misreading or a resample overturns the strength behind
a bill, the correction is an adjustment note against the charge:
drafted by one actor, approved by another, then applied, so the
effective total is always the charge plus its applied notes and
the trail shows who moved money and why. Reconciliation freezes
the same comparison for a whole period: what the charge assumed
against what the discharge record now says.
"""

from __future__ import annotations

from typing import Any

from settlepoint import charging, charging_charges, specs
from settlepoint.errors import duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ADJUSTMENT_KINDS = ("credit", "debit")
ADJUSTMENT_REASONS = (
    "meter_error",
    "strength_resample",
    "volume_correction",
    "tariff_error",
    "late_sample",
    "goodwill",
    "other",
)
ADJUSTMENT_STATUSES = ("draft", "approved", "applied", "rejected", "void")
ADJUSTMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("approved", "rejected", "void"),
    "approved": ("applied", "void"),
    "applied": (),
    "rejected": (),
    "void": (),
}
RECONCILIATION_STATUSES = ("open", "accepted", "disputed", "closed")
RECONCILIATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("accepted", "disputed"),
    "accepted": ("closed",),
    "disputed": ("accepted", "closed"),
    "closed": (),
}


def _applied_sums(store: Store, charge_code: str) -> tuple[int, int, int]:
    row = store.query_one_required(
        "SELECT COALESCE(SUM(CASE WHEN status = 'applied' AND kind = 'credit'"
        "      THEN amount_cents END), 0) AS credits,"
        " COALESCE(SUM(CASE WHEN status = 'applied' AND kind = 'debit'"
        "      THEN amount_cents END), 0) AS debits,"
        " COALESCE(SUM(CASE WHEN status = 'approved' THEN amount_cents END), 0)"
        "   AS approved_pending"
        " FROM charge_adjustments WHERE charge_code = ?",
        (charge_code,),
    )
    return int(row["credits"]), int(row["debits"]), int(row["approved_pending"])


def effective_charge(store: Store, charge_code: str) -> Row:
    """A charge with its applied adjustment notes folded in."""
    charge = charging_charges.get_charge(store, charge_code)
    credits, debits, pending = _applied_sums(store, str(charge["code"]))
    effective = int(charge["total_cents"]) - credits + debits
    return {
        **charge,
        "applied_credit_cents": credits,
        "applied_debit_cents": debits,
        "approved_pending_cents": pending,
        "effective_cents": effective,
        "effective": specs.format_money(effective),
        "partial": pending > 0,
    }


def create_adjustment(
    store: Store,
    actor: str | None,
    code: str,
    charge_code: str,
    adjustment_kind: str,
    adjustment_reason_code: str,
    adjustment_amount_cents: int,
) -> Row:
    """Draft a credit or debit note against a live charge."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(adjustment_kind, ADJUSTMENT_KINDS, "kind")
    reason = specs.require_choice(adjustment_reason_code, ADJUSTMENT_REASONS, "reason_code")
    amount = specs.require_whole(adjustment_amount_cents, "amount_cents", 1, 10**12)
    with store.transaction():
        charge = charging_charges.get_charge(store, charge_code)
        if charge["status"] == "void":
            raise invalid("charge", "a void charge cannot be adjusted")
        if store.exists("charge_adjustments", code):
            raise duplicate("charge adjustment", code)
        if kind == "credit":
            credits, debits, _pending = _applied_sums(store, str(charge["code"]))
            if amount > int(charge["total_cents"]) - credits + debits:
                raise invalid("amount", "credit exceeds the charge's effective total")
        store.execute(
            "INSERT INTO charge_adjustments (code, charge_code, kind, reason_code,"
            " amount_cents, status, requested_by, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                code,
                charge["code"],
                kind,
                reason,
                amount,
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "adjustment_create",
            "trade_consent",
            str(charge["consent_code"]),
            f"{code} {kind} {amount} on {charge['code']} ({reason})",
        )
    return get_adjustment(store, code)


def get_adjustment(store: Store, code: str) -> Row:
    row = store.query_one(
        "SELECT a.*, ch.consent_code, c.customer_code, c.plant_code"
        " FROM charge_adjustments a"
        " JOIN consent_charges ch ON ch.code = a.charge_code"
        " JOIN trade_consents c ON c.code = ch.consent_code WHERE a.code = ?",
        (specs.require_code(code),),
    )
    if row is None:
        raise not_found("charge adjustment", code)
    row["amount"] = specs.format_money(int(row["amount_cents"]))
    return row


def list_adjustments(
    store: Store,
    charge_code: str | None = None,
    status: str | None = None,
    adjustment_kind: str | None = None,
) -> list[Row]:
    charge = specs.optional_code(charge_code, "charge")
    status = specs.optional_choice(status, ADJUSTMENT_STATUSES, "status")
    kind = specs.optional_choice(adjustment_kind, ADJUSTMENT_KINDS, "kind")
    rows = store.query_all(
        "SELECT a.*, ch.consent_code, c.customer_code"
        " FROM charge_adjustments a"
        " JOIN consent_charges ch ON ch.code = a.charge_code"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR a.charge_code = ?) AND (? IS NULL OR a.status = ?)"
        "   AND (? IS NULL OR a.kind = ?)"
        " ORDER BY a.created_at, a.code",
        (charge, charge, status, status, kind, kind),
    )
    for row in rows:
        row["amount"] = specs.format_money(int(row["amount_cents"]))
    return rows


def transition_adjustment(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    adjustment_applied_on: str | None = None,
) -> Row:
    """Approve, apply, reject or void a note.

    Approval is segregated: the actor who drafted a note cannot
    approve or reject it. Applying a credit re-checks the
    effective total inside the transaction, so two approved
    credits cannot together over-credit one charge.
    """
    actor = require_actor(actor)
    status = specs.require_choice(status, ADJUSTMENT_STATUSES, "status")
    applied_on = (
        specs.parse_date(adjustment_applied_on, "applied_on").isoformat()
        if adjustment_applied_on
        else specs.now_utc().date().isoformat()
    )
    with store.transaction():
        note = get_adjustment(store, code)
        specs.require_transition(
            "charge adjustment", ADJUSTMENT_TRANSITIONS, str(note["status"]), status
        )
        if status in ("approved", "rejected") and actor == note["requested_by"]:
            raise invalid("actor", "the requester cannot decide their own adjustment")
        if status == "applied" and note["kind"] == "credit":
            credits, debits, _pending = _applied_sums(store, str(note["charge_code"]))
            charge = charging_charges.get_charge(store, str(note["charge_code"]))
            headroom = int(charge["total_cents"]) - credits + debits
            if int(note["amount_cents"]) > headroom:
                raise invalid("amount", "credit exceeds the charge's effective total")
        decided = status in ("approved", "rejected")
        store.execute(
            "UPDATE charge_adjustments SET status = ?,"
            " decided_by = CASE WHEN ? THEN ? ELSE decided_by END,"
            " decided_at = CASE WHEN ? THEN ? ELSE decided_at END,"
            " applied_on = CASE WHEN ? = 'applied' THEN ? ELSE applied_on END"
            " WHERE code = ?",
            (
                status,
                1 if decided else 0,
                actor,
                1 if decided else 0,
                specs.format_datetime(specs.now_utc()),
                status,
                applied_on,
                note["code"],
            ),
        )
        store.audit(
            actor,
            "adjustment_transition",
            "trade_consent",
            str(note["consent_code"]),
            f"{note['code']} {note['status']}->{status}",
        )
    result = get_adjustment(store, code)
    result["effective"] = effective_charge(store, str(result["charge_code"]))
    return result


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
