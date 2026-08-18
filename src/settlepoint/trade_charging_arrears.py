"""Trade-effluent arrears ageing and customer statements.

What a customer owes, aged by how long each invoiced charge has
been outstanding, and the full statement behind that figure.
Tariff comparisons, trend, grouping and the watchlist live in
``trade_charging_reports``; both net applied adjustment notes
through the same join so effective figures agree.
"""

from __future__ import annotations

from typing import Any

from settlepoint import billing, specs
from settlepoint.store import Store
from settlepoint.trade_charging_reports import _APPLIED_NET_JOIN

Row = dict[str, Any]

_ARREARS_BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "days_over_90")


def _arrears_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    if days_overdue <= 90:
        return "days_61_90"
    return "days_over_90"


def arrears_ageing(
    store: Store, customer_code: str | None = None, arrears_as_of: str | None = None
) -> Row:
    """Unpaid trade-charge invoices aged by customer.

    Only invoiced charges count, at invoice total less payments
    recorded against that invoice; applied adjustment notes are
    shown alongside because they change what should be chased
    even though the issued invoice does not move.
    """
    customer = specs.optional_code(customer_code, "customer")
    as_of = specs.as_of_day(arrears_as_of)
    rows = store.query_all(
        "SELECT c.customer_code, ch.code AS charge_code, ch.consent_code,"
        " i.code AS invoice_code, i.status AS invoice_status,"
        " COALESCE(i.due_on, i.period_end) AS due_on,"
        " i.total_cents, i.paid_cents,"
        " CAST(julianday(?) - julianday(COALESCE(i.due_on, i.period_end))"
        "   AS INTEGER) AS days_overdue,"
        " COALESCE(adj.net_cents, 0) AS adjustment_cents"
        " FROM consent_charges ch"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        " JOIN invoices i ON i.code = ch.invoice_code"
        + _APPLIED_NET_JOIN
        + " WHERE ch.status = 'invoiced' AND i.status != 'void'"
        "   AND i.total_cents > i.paid_cents"
        "   AND (? IS NULL OR c.customer_code = ?)"
        " ORDER BY c.customer_code, due_on, ch.code",
        (as_of.isoformat(), customer, customer),
    )
    customers: dict[str, Row] = {}
    for row in rows:
        row["outstanding_cents"] = int(row["total_cents"]) - int(row["paid_cents"])
        row["bucket"] = _arrears_bucket(int(row["days_overdue"]))
        entry = customers.setdefault(
            str(row["customer_code"]),
            {
                "customer_code": row["customer_code"],
                "invoices": 0,
                "outstanding_cents": 0,
                "adjustment_cents": 0,
                **dict.fromkeys(_ARREARS_BUCKETS, 0),
            },
        )
        entry["invoices"] += 1
        entry["outstanding_cents"] += row["outstanding_cents"]
        entry["adjustment_cents"] += int(row["adjustment_cents"])
        entry[row["bucket"]] += row["outstanding_cents"]
    overdue = sum(int(row["outstanding_cents"]) for row in rows if row["days_overdue"] > 0)
    return {
        "customer_code": customer,
        "as_of": as_of.isoformat(),
        "customers": sorted(customers.values(), key=lambda e: str(e["customer_code"])),
        "invoices": rows,
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "overdue_cents": overdue,
        "partial": overdue > 0,
    }


def customer_statement(store: Store, customer_code: str) -> Row:
    """Every live trade charge for a customer, effective and owed."""
    customer = billing.get_customer(store, customer_code)
    rows = store.query_all(
        "SELECT ch.*, c.plant_code, i.status AS invoice_status,"
        " i.total_cents AS invoice_total_cents, i.paid_cents,"
        " COALESCE(adj.net_cents, 0) AS adjustment_cents"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        " LEFT JOIN invoices i ON i.code = ch.invoice_code"
        + _APPLIED_NET_JOIN
        + " WHERE c.customer_code = ? AND ch.status != 'void'"
        " ORDER BY ch.period_start, ch.code",
        (customer["code"],),
    )
    for row in rows:
        row["effective_cents"] = int(row["total_cents"]) + int(row["adjustment_cents"])
        row["outstanding_cents"] = (
            int(row["invoice_total_cents"]) - int(row["paid_cents"]) if row["invoice_code"] else 0
        )
    return {
        "customer_code": customer["code"],
        "charges": rows,
        "charge_count": len(rows),
        "charged_cents": sum(int(row["total_cents"]) for row in rows),
        "effective_cents": sum(int(row["effective_cents"]) for row in rows),
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "partial": any(row["status"] == "draft" for row in rows),
    }
