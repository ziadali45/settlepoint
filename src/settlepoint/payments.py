"""Invoice payments, balances, aging and collection follow-up.

An invoice is settled by payments, not by flipping its status: each
payment is recorded with method and reference, the invoice's
``paid_cents`` is the sum of its payments, and status follows the
money (issued -> part_paid -> paid). Overpayment is refused rather
than creating a silent credit balance nobody asked for. Aging buckets
use the due date (period end + 30 days unless set explicitly), so
"how late is the money" has one definition everywhere.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.billing import get_customer, get_invoice
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

AGING_BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90")


def record_payment(
    store: Store,
    actor: str | None,
    code: str,
    invoice_code: str,
    paid_on: str,
    amount_cents: int,
    *,
    method: str = "bank_transfer",
    reference: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(paid_on, "paid_on")
    if isinstance(amount_cents, bool) or not isinstance(amount_cents, int):
        raise invalid("amount_cents", "must be a whole number of cents")
    if amount_cents <= 0:
        raise invalid("amount_cents", "must be positive")
    method = specs.require_choice(method, specs.PAYMENT_METHODS, "method")
    with store.transaction():
        invoice = get_invoice(store, invoice_code)
        if invoice["status"] not in ("issued", "part_paid"):
            raise invalid("invoice", f"cannot pay a {invoice['status']} invoice; issue it first")
        balance = int(invoice["balance_cents"])
        if amount_cents > balance:
            raise invalid("amount_cents", f"exceeds the outstanding balance of {balance} cents")
        if store.exists("invoice_payments", code):
            raise duplicate("invoice payment", code)
        store.execute(
            "INSERT INTO invoice_payments (code, invoice_code, paid_on, amount_cents,"
            " method, reference, actor, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                invoice["code"],
                day.isoformat(),
                amount_cents,
                method,
                reference.strip(),
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        paid_total = int(invoice["paid_cents"]) + amount_cents
        new_status = "paid" if paid_total >= int(invoice["total_cents"]) else "part_paid"
        store.execute(
            "UPDATE invoices SET paid_cents = ?, status = ? WHERE code = ?",
            (paid_total, new_status, invoice["code"]),
        )
        store.audit(
            actor,
            "payment",
            "invoice",
            str(invoice["code"]),
            f"{code} amount_cents={amount_cents} status={new_status}",
        )
    result = get_payment(store, code)
    result["invoice_status"] = new_status
    result["balance_cents"] = int(invoice["total_cents"]) - paid_total
    return result


def get_payment(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("invoice_payments", "invoice payment", code)
    row["amount"] = specs.format_money(int(row["amount_cents"]))
    return row


def list_payments(
    store: Store, invoice_code: str | None = None, customer_code: str | None = None
) -> list[dict[str, Any]]:
    invoice = specs.optional_code(invoice_code, "invoice")
    customer = specs.optional_code(customer_code, "customer")
    rows = store.query_all(
        "SELECT p.*, i.customer_code FROM invoice_payments p"
        " JOIN invoices i ON i.code = p.invoice_code"
        " WHERE (? IS NULL OR p.invoice_code = ?)"
        " AND (? IS NULL OR i.customer_code = ?)"
        " ORDER BY p.paid_on, p.code",
        (invoice, invoice, customer, customer),
    )
    for row in rows:
        row["amount"] = specs.format_money(int(row["amount_cents"]))
    return rows


def customer_statement(store: Store, customer_code: str) -> dict[str, Any]:
    """Every invoice for a customer with paid/balance, plus totals."""
    customer = get_customer(store, customer_code)
    invoices = store.query_all(
        "SELECT code, period_start, period_end, due_on, status, total_cents,"
        " paid_cents, total_cents - paid_cents AS balance_cents"
        " FROM invoices WHERE customer_code = ? ORDER BY period_start, code",
        (customer["code"],),
    )
    open_rows = [row for row in invoices if row["status"] in ("issued", "part_paid")]
    return {
        "customer_code": customer["code"],
        "customer_name": customer["name"],
        "invoices": invoices,
        "payments": list_payments(store, customer_code=str(customer["code"])),
        "invoiced_cents": sum(
            int(row["total_cents"]) for row in invoices if row["status"] != "void"
        ),
        "paid_cents": sum(int(row["paid_cents"]) for row in invoices),
        "outstanding_cents": sum(int(row["balance_cents"]) for row in open_rows),
        "open_invoices": len(open_rows),
    }
