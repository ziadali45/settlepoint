"""Work-order costing: labour, parts, estimates and variance.

A work order's recorded ``cost_cents`` is a single number someone
typed at completion. Costing entries replace that guess with evidence:
hours at a rate, parts at a unit cost, each rounded half-up to exact
cents when recorded. The order total is the sum of its entries; the
typed figure is kept only as a reconciliation check, and variance
against the estimate is reported before it becomes a surprise.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.maintenance import get_work_order
from settlepoint.people import get_operator
from settlepoint.store import Store, require_actor

MAX_SHIFT_HOURS = 24.0


def _entry_cost(quantity: float, unit_cents: int) -> int:
    amount = (Decimal(str(quantity)) * Decimal(unit_cents)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(amount)


def _check_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise invalid(field, "must be a non-negative whole number of cents")
    return value


def set_estimate(
    store: Store, actor: str | None, work_order_code: str, estimate_cents: int
) -> dict[str, Any]:
    actor = require_actor(actor)
    estimate = _check_cents(estimate_cents, "estimate_cents")
    with store.transaction():
        order = get_work_order(store, work_order_code)
        if order["status"] in ("completed", "cancelled"):
            raise invalid("work_order", f"cannot re-estimate a {order['status']} work order")
        store.execute(
            "UPDATE work_orders SET estimate_cents = ? WHERE code = ?", (estimate, order["code"])
        )
        store.audit(
            actor, "estimate", "work_order", str(order["code"]), f"estimate_cents={estimate}"
        )
    return work_order_cost(store, str(order["code"]))


def add_labour(
    store: Store,
    actor: str | None,
    work_order_code: str,
    worked_on: str,
    hours: float,
    rate_cents_per_hour: int,
    *,
    operator_code: str | None = None,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(worked_on, "worked_on")
    hours = specs.require_positive(hours, "hours")
    if hours > MAX_SHIFT_HOURS:
        raise invalid("hours", f"one entry cannot exceed {MAX_SHIFT_HOURS} hours")
    rate = _check_cents(rate_cents_per_hour, "rate_cents_per_hour")
    cost = _entry_cost(hours, rate)
    with store.transaction():
        order = get_work_order(store, work_order_code)
        if order["status"] == "cancelled":
            raise invalid("work_order", "cannot book labour to a cancelled work order")
        operator = get_operator(store, operator_code) if operator_code else None
        cursor = store.execute(
            "INSERT INTO work_order_labour (work_order_code, operator_code, worked_on,"
            " hours, rate_cents_per_hour, cost_cents, note, actor, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order["code"],
                operator["code"] if operator else None,
                day.isoformat(),
                hours,
                rate,
                cost,
                note.strip(),
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor, "labour_add", "work_order", str(order["code"]), f"{hours}h cost_cents={cost}"
        )
        entry_id = int(cursor.lastrowid or 0)
    return {
        "id": entry_id,
        "work_order_code": order["code"],
        "operator_code": operator["code"] if operator else None,
        "worked_on": day.isoformat(),
        "hours": hours,
        "rate_cents_per_hour": rate,
        "cost_cents": cost,
    }


def add_part(
    store: Store,
    actor: str | None,
    work_order_code: str,
    description: str,
    quantity: float,
    unit_cost_cents: int,
    *,
    supplier: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    description = specs.require_text(description, "description")
    quantity = specs.require_positive(quantity, "quantity")
    unit_cost = _check_cents(unit_cost_cents, "unit_cost_cents")
    cost = _entry_cost(quantity, unit_cost)
    with store.transaction():
        order = get_work_order(store, work_order_code)
        if order["status"] == "cancelled":
            raise invalid("work_order", "cannot book parts to a cancelled work order")
        cursor = store.execute(
            "INSERT INTO work_order_parts (work_order_code, description, quantity,"
            " unit_cost_cents, cost_cents, supplier, actor, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                order["code"],
                description,
                quantity,
                unit_cost,
                cost,
                supplier.strip(),
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor, "part_add", "work_order", str(order["code"]), f"{description} cost_cents={cost}"
        )
        entry_id = int(cursor.lastrowid or 0)
    return {
        "id": entry_id,
        "work_order_code": order["code"],
        "description": description,
        "quantity": quantity,
        "unit_cost_cents": unit_cost,
        "cost_cents": cost,
        "supplier": supplier.strip(),
    }


def work_order_cost(store: Store, work_order_code: str) -> dict[str, Any]:
    """Entry-backed total with estimate variance and reconciliation."""
    order = get_work_order(store, work_order_code)
    labour = store.query_all(
        "SELECT * FROM work_order_labour WHERE work_order_code = ? ORDER BY worked_on, id",
        (order["code"],),
    )
    parts = store.query_all(
        "SELECT * FROM work_order_parts WHERE work_order_code = ? ORDER BY id", (order["code"],)
    )
    labour_cents = sum(int(row["cost_cents"]) for row in labour)
    parts_cents = sum(int(row["cost_cents"]) for row in parts)
    total = labour_cents + parts_cents
    estimate = int(order["estimate_cents"])
    recorded = int(order["cost_cents"])
    return {
        "work_order_code": order["code"],
        "plant_code": order["plant_code"],
        "asset_code": order["asset_code"],
        "status": order["status"],
        "labour_entries": labour,
        "labour_hours": round(sum(float(row["hours"]) for row in labour), 3),
        "labour_cents": labour_cents,
        "parts_entries": parts,
        "parts_cents": parts_cents,
        "total_cents": total,
        "total": specs.format_money(total),
        "estimate_cents": estimate,
        "variance_cents": total - estimate,
        "variance_pct": round(100.0 * (total - estimate) / estimate, 2) if estimate else None,
        "over_estimate": bool(estimate) and total > estimate,
        "recorded_cost_cents": recorded,
        "reconciled": recorded == 0 or recorded == total,
        "unexplained_cents": recorded - total if recorded else 0,
    }
