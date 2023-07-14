"""Chemical purchase orders: order, receive into stock, chase late.

A purchase order closes the loop the stock forecast opens: forecast
says what to order, the order records supplier, quantities and
agreed unit costs, and goods receipt moves quantities into the stock
ledger line by line. Partial deliveries are normal, so status
follows received quantities (ordered -> part_received -> received)
and over-receipt is refused rather than inflating stock. Late orders
are reported against expected date so expediting has a list.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import chemicals, plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("ordered", "cancelled"),
    "ordered": ("part_received", "received", "cancelled"),
    "part_received": ("received",),
    "received": (),
    "cancelled": (),
}


def _line_cost(quantity: float, unit_cost_cents: int) -> int:
    amount = (Decimal(str(quantity)) * Decimal(unit_cost_cents)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(amount)


def create_order(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    supplier: str,
    lines: list[tuple[str, float, int]],
    *,
    expected_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    supplier = specs.require_text(supplier, "supplier")
    if not lines:
        raise invalid("lines", "a purchase order needs at least one line")
    expected = specs.parse_date(expected_on, "expected_on") if expected_on else None
    checked: list[tuple[str, float, int]] = []
    for chemical_code, quantity, unit_cost in lines:
        quantity = specs.require_positive(quantity, "quantity")
        if unit_cost < 0:
            raise invalid("unit_cost_cents", "must not be negative")
        checked.append((specs.require_code(chemical_code), quantity, unit_cost))
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        for chemical_code, _, _ in checked:
            chemicals.get_chemical(store, chemical_code)
        if store.exists("purchase_orders", code):
            raise duplicate("purchase order", code)
        store.execute(
            "INSERT INTO purchase_orders (code, plant_code, supplier, status,"
            " expected_on, created_at) VALUES (?, ?, ?, 'draft', ?, ?)",
            (
                code,
                plant["code"],
                supplier,
                expected.isoformat() if expected else None,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        for index, (chemical_code, quantity, unit_cost) in enumerate(checked, 1):
            store.execute(
                "INSERT INTO purchase_order_lines (order_code, line_no,"
                " chemical_code, quantity, unit_cost_cents) VALUES (?, ?, ?, ?, ?)",
                (code, index, chemical_code, quantity, unit_cost),
            )
        store.audit(actor, "create", "purchase_order", code, supplier)
    return get_order(store, code)


def get_order(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("purchase_orders", "purchase order", code)
    lines = store.query_all(
        "SELECT * FROM purchase_order_lines WHERE order_code = ? ORDER BY line_no", (row["code"],)
    )
    for line in lines:
        line["line_cost_cents"] = _line_cost(float(line["quantity"]), int(line["unit_cost_cents"]))
        line["outstanding_quantity"] = round(
            float(line["quantity"]) - float(line["received_quantity"]), 6
        )
    row["lines"] = lines
    row["total_cents"] = sum(int(line["line_cost_cents"]) for line in lines)
    row["total"] = specs.format_money(int(row["total_cents"]))
    return row


def list_orders(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, specs.PURCHASE_ORDER_STATUSES
    )
    rows = store.list_rows("purchase_orders", "created_at, code", filters)
    for row in rows:
        totals = store.query_one_required(
            "SELECT COALESCE(SUM(quantity * unit_cost_cents), 0) AS total"
            " FROM purchase_order_lines WHERE order_code = ?",
            (row["code"],),
        )
        row["total_cents"] = round(float(totals["total"]))
    return rows


def transition_order(
    store: Store, actor: str | None, code: str, status: str, on_date: str | None = None
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.PURCHASE_ORDER_STATUSES, "status")
    day = specs.as_of_day(on_date)
    with store.transaction():
        order = get_order(store, code)
        current = str(order["status"])
        specs.require_transition("purchase order", _TRANSITIONS, current, status)
        ordered_on = order["ordered_on"]
        if status == "ordered":
            ordered_on = day.isoformat()
        store.execute(
            "UPDATE purchase_orders SET status = ?, ordered_on = ? WHERE code = ?",
            (status, ordered_on, order["code"]),
        )
        store.audit(actor, "status", "purchase_order", str(order["code"]), f"{current}->{status}")
    return get_order(store, code)


def receive_line(
    store: Store,
    actor: str | None,
    code: str,
    line_no: int,
    quantity: float,
    on_date: str | None = None,
) -> dict[str, Any]:
    """Receive part or all of one line into the stock ledger."""
    actor = require_actor(actor)
    quantity = specs.require_positive(quantity, "quantity")
    day = specs.as_of_day(on_date)
    with store.transaction():
        order = get_order(store, code)
        if order["status"] not in ("ordered", "part_received"):
            raise invalid("status", f"cannot receive against a {order['status']} order")
        line = next((row for row in order["lines"] if int(row["line_no"]) == line_no), None)
        if line is None:
            raise invalid("line_no", f"order has no line {line_no}")
        outstanding = float(line["outstanding_quantity"])
        if quantity > outstanding:
            raise invalid("quantity", f"exceeds outstanding {outstanding} on line {line_no}")
        chemicals.receive_stock(
            store,
            actor,
            str(order["plant_code"]),
            str(line["chemical_code"]),
            quantity,
            note=f"PO {order['code']} line {line_no}",
        )
        store.execute(
            "UPDATE purchase_order_lines SET received_quantity = received_quantity + ?"
            " WHERE order_code = ? AND line_no = ?",
            (quantity, order["code"], line_no),
        )
        refreshed = get_order(store, code)
        fully = all(float(row["outstanding_quantity"]) <= 0 for row in refreshed["lines"])
        new_status = "received" if fully else "part_received"
        store.execute(
            "UPDATE purchase_orders SET status = ?, received_on = ? WHERE code = ?",
            (new_status, day.isoformat() if fully else order["received_on"], order["code"]),
        )
        store.audit(
            actor,
            "receive",
            "purchase_order",
            str(order["code"]),
            f"line={line_no} quantity={quantity} status={new_status}",
        )
    return get_order(store, code)


def late_orders(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    """Ordered/part-received orders past their expected date."""
    day = specs.as_of_day(as_of)
    rows = store.query_all(
        "SELECT *, CAST(julianday(?) - julianday(expected_on) AS INTEGER) AS days_late"
        " FROM purchase_orders"
        " WHERE status IN ('ordered', 'part_received')"
        " AND expected_on IS NOT NULL AND expected_on < ?"
        " ORDER BY days_late DESC, code",
        (day.isoformat(), day.isoformat()),
    )
    for row in rows:
        order = get_order(store, str(row["code"]))
        row["total_cents"] = order["total_cents"]
        row["outstanding_lines"] = sum(
            1 for line in order["lines"] if float(line["outstanding_quantity"]) > 0
        )
    return rows
