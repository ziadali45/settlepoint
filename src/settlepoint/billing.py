"""Flow readings, customers, and usage billing in exact USD cents."""

from __future__ import annotations

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("part_paid", "paid", "void"),
    "part_paid": ("paid", "void"),
    "paid": (),
    "void": (),
}


def record_flow(
    store: Store,
    actor: str | None,
    plant_code: str,
    reading_date: str,
    flow_m3: float,
    rainfall_mm: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(reading_date, "reading_date")
    flow = specs.require_non_negative(flow_m3, "flow_m3")
    rainfall = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    with store.transaction():
        plant = get_plant(store, plant_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM flow_readings WHERE plant_code = ? AND reading_date = ?",
            (plant["code"], day.isoformat()),
        )
        if existing is not None:
            raise duplicate("flow reading", f"{plant['code']}/{day.isoformat()}")
        store.execute(
            "INSERT INTO flow_readings (plant_code, reading_date, flow_m3, rainfall_mm)"
            " VALUES (?, ?, ?, ?)",
            (plant["code"], day.isoformat(), flow, rainfall),
        )
        store.audit(
            actor, "flow_record", "plant", str(plant["code"]), f"{day.isoformat()} flow_m3={flow}"
        )
    return {
        "plant_code": plant["code"],
        "reading_date": day.isoformat(),
        "flow_m3": flow,
        "rainfall_mm": rainfall,
        "utilisation_pct": round(100.0 * flow / float(plant["design_flow_m3d"]), 2),
    }


def list_flow(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = get_plant(store, plant_code)
    return store.query_all(
        "SELECT *, ROUND(100.0 * flow_m3 / ?, 2) AS utilisation_pct FROM flow_readings"
        " WHERE plant_code = ? AND (? IS NULL OR reading_date >= ?)"
        " AND (? IS NULL OR reading_date <= ?) ORDER BY reading_date",
        (plant["design_flow_m3d"], plant["code"], *specs.optional_date_range(since, until)),
    )


def flow_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    since_day = specs.parse_date(since, "since")
    until_day = specs.parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    row = store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS total_flow_m3,"
        " COALESCE(AVG(flow_m3), 0) AS mean_flow_m3,"
        " COALESCE(MAX(flow_m3), 0) AS peak_flow_m3,"
        " COALESCE(SUM(rainfall_mm), 0) AS total_rainfall_mm,"
        " SUM(CASE WHEN flow_m3 > ? THEN 1 ELSE 0 END) AS over_design_days"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["design_flow_m3d"], plant["code"], since_day.isoformat(), until_day.isoformat()),
    )
    expected_days = (until_day - since_day).days + 1
    return {
        "plant_code": plant["code"],
        "since": since_day.isoformat(),
        "until": until_day.isoformat(),
        "expected_days": expected_days,
        "recorded_days": int(row["days"]),
        "missing_days": expected_days - int(row["days"]),
        "total_flow_m3": float(row["total_flow_m3"]),
        "mean_flow_m3": round(float(row["mean_flow_m3"]), 2),
        "peak_flow_m3": float(row["peak_flow_m3"]),
        "total_rainfall_mm": float(row["total_rainfall_mm"]),
        "over_design_days": int(row["over_design_days"] or 0),
    }


def create_customer(store: Store, actor: str | None, code: str, name: str) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    with store.transaction():
        if store.exists("customers", code):
            raise duplicate("customer", code)
        store.execute(
            "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
            (code, name, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "customer", code, name)
    return get_customer(store, code)


def get_customer(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("customers", "customer", code)


def list_customers(store: Store) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT c.*, COUNT(i.code) AS invoices,"
        " COALESCE(SUM(CASE WHEN i.status IN ('issued', 'part_paid')"
        "   THEN i.total_cents - i.paid_cents END), 0) AS outstanding_cents"
        " FROM customers c LEFT JOIN invoices i ON i.customer_code = c.code"
        " GROUP BY c.code ORDER BY c.code"
    )


def _line_amount(quantity: float, unit_price_cents: int) -> int:
    amount = (Decimal(str(quantity)) * Decimal(unit_price_cents)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(amount)


def create_invoice(
    store: Store,
    actor: str | None,
    code: str,
    customer_code: str,
    period_start: str,
    period_end: str,
    lines: list[tuple[str, float, int]],
    *,
    due_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    start = specs.parse_date(period_start, "period_start")
    end = specs.parse_date(period_end, "period_end")
    if end < start:
        raise invalid("period_end", "must not precede period_start")
    due = specs.parse_date(due_on, "due_on") if due_on else None
    if due is not None and due < end:
        raise invalid("due_on", "must not precede period_end")
    if not lines:
        raise invalid("lines", "an invoice needs at least one line")
    checked: list[tuple[str, float, int, int]] = []
    for description, quantity, unit_price in lines:
        description = specs.require_text(description, "description")
        quantity = specs.require_non_negative(quantity, "quantity")
        if unit_price < 0:
            raise invalid("unit_price_cents", "must not be negative")
        checked.append((description, quantity, unit_price, _line_amount(quantity, unit_price)))
    total = sum(amount for _, _, _, amount in checked)
    with store.transaction():
        customer = get_customer(store, customer_code)
        if store.exists("invoices", code):
            raise duplicate("invoice", code)
        store.execute(
            "INSERT INTO invoices (code, customer_code, period_start, period_end,"
            " status, total_cents, created_at, due_on)"
            " VALUES (?, ?, ?, ?, 'draft', ?, ?, ?)",
            (
                code,
                customer["code"],
                start.isoformat(),
                end.isoformat(),
                total,
                specs.format_datetime(specs.now_utc()),
                due.isoformat() if due else None,
            ),
        )
        for index, (description, quantity, unit_price, amount) in enumerate(checked, 1):
            store.execute(
                "INSERT INTO invoice_lines (invoice_code, line_no, description,"
                " quantity, unit_price_cents, amount_cents) VALUES (?, ?, ?, ?, ?, ?)",
                (code, index, description, quantity, unit_price, amount),
            )
        store.audit(actor, "create", "invoice", code, f"total_cents={total}")
    return get_invoice(store, code)


def get_invoice(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("invoices", "invoice", code)
    row["lines"] = store.query_all(
        "SELECT * FROM invoice_lines WHERE invoice_code = ? ORDER BY line_no", (row["code"],)
    )
    row["total"] = specs.format_money(int(row["total_cents"]))
    row["balance_cents"] = int(row["total_cents"]) - int(row["paid_cents"])
    row["balance"] = specs.format_money(int(row["balance_cents"]))
    return row


def list_invoices(
    store: Store, customer_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "customer_code", customer_code, "customer", status, specs.INVOICE_STATUSES
    )
    return store.list_rows("invoices", "period_start, code", filters)


def transition_invoice(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.INVOICE_STATUSES, "status")
    with store.transaction():
        invoice = get_invoice(store, code)
        current = str(invoice["status"])
        specs.require_transition("invoice", _INVOICE_TRANSITIONS, current, status)
        due = invoice["due_on"]
        if status == "issued" and not due:
            # Standard terms: payment due 30 days after the period ends.
            period_end = specs.parse_date(str(invoice["period_end"]), "period_end")
            due = (period_end + timedelta(days=30)).isoformat()
        paid = int(invoice["total_cents"]) if status == "paid" else int(invoice["paid_cents"])
        store.execute(
            "UPDATE invoices SET status = ?, due_on = ?, paid_cents = ? WHERE code = ?",
            (status, due, paid, invoice["code"]),
        )
        store.audit(actor, "status", "invoice", str(invoice["code"]), f"{current}->{status}")
    return get_invoice(store, code)


def revenue_summary(store: Store) -> dict[str, Any]:
    rows = store.query_all(
        "SELECT status, COUNT(*) AS invoices, COALESCE(SUM(total_cents), 0) AS total_cents,"
        " COALESCE(SUM(paid_cents), 0) AS paid_cents"
        " FROM invoices GROUP BY status ORDER BY status"
    )
    outstanding = sum(
        int(row["total_cents"]) - int(row["paid_cents"])
        for row in rows
        if row["status"] in ("issued", "part_paid")
    )
    collected = sum(int(row["paid_cents"]) for row in rows)
    return {"by_status": rows, "outstanding_cents": outstanding, "collected_cents": collected}
