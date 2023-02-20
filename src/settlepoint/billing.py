"""Flow readings, customers, and usage billing in exact USD cents."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, invalid_transition, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_INVOICE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("issued", "void"),
    "issued": ("paid", "void"),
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
    since_day = specs.parse_date(since, "since") if since else None
    until_day = specs.parse_date(until, "until") if until else None
    if since_day and until_day and until_day < since_day:
        raise invalid("until", "must not precede since")
    return store.query_all(
        "SELECT *, ROUND(100.0 * flow_m3 / ?, 2) AS utilisation_pct FROM flow_readings"
        " WHERE plant_code = ? AND (? IS NULL OR reading_date >= ?)"
        " AND (? IS NULL OR reading_date <= ?) ORDER BY reading_date",
        (
            plant["design_flow_m3d"],
            plant["code"],
            since_day.isoformat() if since_day else None,
            since_day.isoformat() if since_day else None,
            until_day.isoformat() if until_day else None,
            until_day.isoformat() if until_day else None,
        ),
    )


def flow_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    since_day = specs.parse_date(since, "since")
    until_day = specs.parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    row = store.query_one(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS total_flow_m3,"
        " COALESCE(AVG(flow_m3), 0) AS mean_flow_m3,"
        " COALESCE(MAX(flow_m3), 0) AS peak_flow_m3,"
        " COALESCE(SUM(rainfall_mm), 0) AS total_rainfall_mm,"
        " SUM(CASE WHEN flow_m3 > ? THEN 1 ELSE 0 END) AS over_design_days"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["design_flow_m3d"], plant["code"], since_day.isoformat(), until_day.isoformat()),
    )
    assert row is not None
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
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM customers WHERE code = ?", (code,))
    if row is None:
        raise not_found("customer", code)
    return row


def list_customers(store: Store) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT c.*, COUNT(i.code) AS invoices,"
        " COALESCE(SUM(CASE WHEN i.status = 'issued' THEN i.total_cents END), 0)"
        "   AS outstanding_cents"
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
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    start = specs.parse_date(period_start, "period_start")
    end = specs.parse_date(period_end, "period_end")
    if end < start:
        raise invalid("period_end", "must not precede period_start")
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
            " status, total_cents, created_at) VALUES (?, ?, ?, ?, 'draft', ?, ?)",
            (
                code,
                customer["code"],
                start.isoformat(),
                end.isoformat(),
                total,
                specs.format_datetime(specs.now_utc()),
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
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM invoices WHERE code = ?", (code,))
    if row is None:
        raise not_found("invoice", code)
    row = dict(row)
    row["lines"] = store.query_all(
        "SELECT * FROM invoice_lines WHERE invoice_code = ? ORDER BY line_no", (code,)
    )
    row["total"] = specs.format_money(int(row["total_cents"]))
    return row


def list_invoices(
    store: Store, customer_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.INVOICE_STATUSES, "status")
    customer = specs.require_code(customer_code, "customer") if customer_code else None
    return store.query_all(
        "SELECT * FROM invoices WHERE (? IS NULL OR customer_code = ?)"
        " AND (? IS NULL OR status = ?) ORDER BY period_start, code",
        (customer, customer, status, status),
    )


def transition_invoice(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.INVOICE_STATUSES, "status")
    with store.transaction():
        invoice = get_invoice(store, code)
        current = str(invoice["status"])
        if status not in _INVOICE_TRANSITIONS[current]:
            raise invalid_transition("invoice", current, status)
        store.execute("UPDATE invoices SET status = ? WHERE code = ?", (status, invoice["code"]))
        store.audit(actor, "status", "invoice", str(invoice["code"]), f"{current}->{status}")
    return get_invoice(store, code)


def revenue_summary(store: Store) -> dict[str, Any]:
    rows = store.query_all(
        "SELECT status, COUNT(*) AS invoices, COALESCE(SUM(total_cents), 0) AS total_cents"
        " FROM invoices GROUP BY status ORDER BY status"
    )
    by_status = {str(r["status"]): r for r in rows}
    return {
        "by_status": rows,
        "outstanding_cents": int(by_status.get("issued", {}).get("total_cents", 0)),
        "collected_cents": int(by_status.get("paid", {}).get("total_cents", 0)),
    }
