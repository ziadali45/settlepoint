"""Persisted trade-effluent charges: draft, invoice, void, totals.

Tariffs and period pricing stay in ``charging``; this module owns
the charge lifecycle once an estimate is persisted as a draft.
"""

from __future__ import annotations

from typing import Any

from settlepoint import billing, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor
from settlepoint.trade import get_consent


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


def invoice_charge(store: Store, actor: str | None, code: str, invoice_code: str) -> dict[str, Any]:
    """Turn a draft charge into a customer invoice with priced lines.

    The invoice lines carry the fixed, variable and surcharge elements
    separately so the customer can see what strength cost them; the
    invoice total therefore equals the charge total exactly.
    """
    actor = require_actor(actor)
    with store.transaction():
        charge = get_charge(store, code)
        specs.require_transition(
            "consent charge",
            {"draft": ("invoiced",), "invoiced": (), "void": ()},
            str(charge["status"]),
            "invoiced",
        )
        consent = get_consent(store, str(charge["consent_code"]))
        lines: list[tuple[str, float, int]] = [
            (
                f"Trade effluent fixed charge {charge['consent_code']}",
                1.0,
                int(charge["fixed_cents"]),
            ),
            (
                f"Volume and strength {charge['volume_m3']} m3"
                f" BOD {charge['bod_kg']} kg SS {charge['ss_kg']} kg",
                1.0,
                int(charge["variable_cents"]),
            ),
        ]
        if int(charge["surcharge_cents"]):
            lines.append(("Flow exceedance surcharge", 1.0, int(charge["surcharge_cents"])))
        invoice = billing.create_invoice(
            store,
            actor,
            invoice_code,
            str(consent["customer_code"]),
            str(charge["period_start"]),
            str(charge["period_end"]),
            lines,
        )
        if int(invoice["total_cents"]) != int(charge["total_cents"]):
            raise invalid("invoice", "invoice total does not match the charge total")
        store.execute(
            "UPDATE consent_charges SET status = 'invoiced', invoice_code = ? WHERE code = ?",
            (invoice["code"], charge["code"]),
        )
        store.audit(
            actor,
            "charge_invoice",
            "trade_consent",
            str(charge["consent_code"]),
            f"{charge['code']} -> {invoice['code']}",
        )
    result = get_charge(store, code)
    result["invoice"] = invoice
    return result


def void_charge(store: Store, actor: str | None, code: str) -> dict[str, Any]:
    """Void a draft charge; the voided row stays for audit."""
    actor = require_actor(actor)
    with store.transaction():
        charge = get_charge(store, code)
        specs.require_transition(
            "consent charge",
            {"draft": ("void",), "invoiced": (), "void": ()},
            str(charge["status"]),
            "void",
        )
        store.execute(
            "UPDATE consent_charges SET status = 'void' WHERE code = ?", (charge["code"],)
        )
        store.audit(
            actor, "charge_void", "trade_consent", str(charge["consent_code"]), str(charge["code"])
        )
    return get_charge(store, code)


def charge_summary(store: Store, customer_code: str | None = None) -> dict[str, Any]:
    """Charged totals by status, optionally for one customer."""
    customer = specs.optional_code(customer_code, "customer")
    rows = store.query_all(
        "SELECT ch.status, COUNT(*) AS charges,"
        " COALESCE(SUM(ch.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ch.volume_m3), 0) AS volume_m3"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR c.customer_code = ?)"
        " GROUP BY ch.status ORDER BY ch.status",
        (customer, customer),
    )
    by_status = {str(row["status"]): row for row in rows}
    return {
        "customer_code": customer,
        "by_status": rows,
        "draft_cents": int(by_status.get("draft", {}).get("total_cents", 0)),
        "invoiced_cents": int(by_status.get("invoiced", {}).get("total_cents", 0)),
        "void_cents": int(by_status.get("void", {}).get("total_cents", 0)),
    }
