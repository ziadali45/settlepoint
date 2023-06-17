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


def _bucket_for(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "1_30"
    if days_overdue <= 60:
        return "31_60"
    if days_overdue <= 90:
        return "61_90"
    return "over_90"


def aging_report(store: Store, as_of: str | None = None) -> dict[str, Any]:
    """Outstanding balances bucketed by days past due, worst first."""
    day = specs.as_of_day(as_of)
    rows = store.query_all(
        "SELECT i.code, i.customer_code, i.due_on, i.status,"
        " i.total_cents - i.paid_cents AS balance_cents,"
        " CAST(julianday(?) - julianday(COALESCE(i.due_on, i.period_end)) AS INTEGER)"
        "   AS days_overdue"
        " FROM invoices i WHERE i.status IN ('issued', 'part_paid')"
        " ORDER BY days_overdue DESC, i.code",
        (day.isoformat(),),
    )
    buckets: dict[str, dict[str, int]] = {
        name: {"invoices": 0, "balance_cents": 0} for name in AGING_BUCKETS
    }
    for row in rows:
        row["bucket"] = _bucket_for(int(row["days_overdue"]))
        buckets[str(row["bucket"])]["invoices"] += 1
        buckets[str(row["bucket"])]["balance_cents"] += int(row["balance_cents"])
    overdue = [row for row in rows if int(row["days_overdue"]) > 0]
    return {
        "as_of": day.isoformat(),
        "buckets": buckets,
        "invoices": rows,
        "outstanding_cents": sum(int(row["balance_cents"]) for row in rows),
        "overdue_cents": sum(int(row["balance_cents"]) for row in overdue),
        "overdue_invoices": len(overdue),
        "oldest_days_overdue": max((int(row["days_overdue"]) for row in rows), default=0),
    }


def collection_follow_up(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    """Customers to chase, ranked by overdue balance, with a suggested step."""
    report = aging_report(store, as_of)
    by_customer: dict[str, dict[str, Any]] = {}
    for row in report["invoices"]:
        if int(row["days_overdue"]) <= 0:
            continue
        entry = by_customer.setdefault(
            str(row["customer_code"]),
            {
                "customer_code": row["customer_code"],
                "overdue_cents": 0,
                "overdue_invoices": 0,
                "oldest_days_overdue": 0,
                "invoice_codes": [],
            },
        )
        entry["overdue_cents"] += int(row["balance_cents"])
        entry["overdue_invoices"] += 1
        entry["oldest_days_overdue"] = max(
            int(entry["oldest_days_overdue"]), int(row["days_overdue"])
        )
        entry["invoice_codes"].append(row["code"])
    follow_up = sorted(by_customer.values(), key=lambda entry: -int(entry["overdue_cents"]))
    for entry in follow_up:
        oldest = int(entry["oldest_days_overdue"])
        if oldest > 90:
            entry["suggested_action"] = "escalate: consider suspending consents"
        elif oldest > 60:
            entry["suggested_action"] = "formal demand letter"
        elif oldest > 30:
            entry["suggested_action"] = "second reminder with statement"
        else:
            entry["suggested_action"] = "friendly reminder"
        entry["overdue"] = specs.format_money(int(entry["overdue_cents"]))
    return follow_up


def payment_summary(
    store: Store, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Cash collected in a window, split by method."""
    rows = store.query_all(
        "SELECT method, COUNT(*) AS payments, SUM(amount_cents) AS amount_cents"
        " FROM invoice_payments"
        " WHERE (? IS NULL OR paid_on >= ?) AND (? IS NULL OR paid_on <= ?)"
        " GROUP BY method ORDER BY method",
        specs.optional_date_range(since, until),
    )
    total = sum(int(row["amount_cents"]) for row in rows)
    return {
        "by_method": rows,
        "payments": sum(int(row["payments"]) for row in rows),
        "collected_cents": total,
        "collected": specs.format_money(total),
    }
