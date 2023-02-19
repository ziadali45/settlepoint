"""Maintenance work orders and operational incidents."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.assets import get_asset
from settlepoint.errors import duplicate, invalid, invalid_transition, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_WORK_ORDER_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "on_hold", "cancelled"),
    "in_progress": ("on_hold", "completed", "cancelled"),
    "on_hold": ("in_progress", "cancelled"),
    "completed": (),
    "cancelled": (),
}
_INCIDENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("contained", "closed"),
    "contained": ("open", "closed"),
    "closed": (),
}


def create_work_order(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    title: str,
    *,
    asset_code: str | None = None,
    priority: str = "normal",
    due_on: str | None = None,
    assignee: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    title = specs.require_text(title, "title")
    priority = specs.require_choice(priority, specs.WORK_ORDER_PRIORITIES, "priority")
    due = specs.parse_date(due_on, "due_on") if due_on else None
    with store.transaction():
        plant = get_plant(store, plant_code)
        asset = get_asset(store, asset_code) if asset_code else None
        if asset is not None and asset["plant_code"] != plant["code"]:
            raise invalid("asset", "belongs to a different plant")
        if store.exists("work_orders", code):
            raise duplicate("work order", code)
        store.execute(
            "INSERT INTO work_orders (code, plant_code, asset_code, title, priority,"
            " status, due_on, assignee, cost_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'open', ?, ?, 0, ?)",
            (
                code,
                plant["code"],
                asset["code"] if asset else None,
                title,
                priority,
                due.isoformat() if due else None,
                assignee.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "work_order", code, title)
    return get_work_order(store, code)


def get_work_order(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM work_orders WHERE code = ?", (code,))
    if row is None:
        raise not_found("work order", code)
    return row


def list_work_orders(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.WORK_ORDER_STATUSES, "status")
    if priority is not None:
        priority = specs.require_choice(priority, specs.WORK_ORDER_PRIORITIES, "priority")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM work_orders WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?) AND (? IS NULL OR priority = ?)"
        " ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1"
        "   WHEN 'normal' THEN 2 ELSE 3 END, due_on IS NULL, due_on, code",
        (plant, plant, status, status, priority, priority),
    )


def transition_work_order(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    cost_cents: int | None = None,
    assignee: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.WORK_ORDER_STATUSES, "status")
    if cost_cents is not None and cost_cents < 0:
        raise invalid("cost_cents", "must not be negative")
    with store.transaction():
        order = get_work_order(store, code)
        current = str(order["status"])
        if status not in _WORK_ORDER_TRANSITIONS[current]:
            raise invalid_transition("work order", current, status)
        completed_at = specs.format_datetime(specs.now_utc()) if status == "completed" else None
        store.execute(
            "UPDATE work_orders SET status = ?,"
            " cost_cents = COALESCE(?, cost_cents),"
            " assignee = COALESCE(?, assignee),"
            " completed_at = COALESCE(?, completed_at) WHERE code = ?",
            (
                status,
                cost_cents,
                assignee.strip() if assignee else None,
                completed_at,
                order["code"],
            ),
        )
        store.audit(actor, "status", "work_order", str(order["code"]), f"{current}->{status}")
    return get_work_order(store, code)


def overdue_work_orders(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    return store.query_all(
        "SELECT *, CAST(julianday(?) - julianday(due_on) AS INTEGER) AS days_overdue"
        " FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold')"
        "   AND due_on IS NOT NULL AND due_on < ?"
        " ORDER BY days_overdue DESC, code",
        (day.isoformat(), day.isoformat()),
    )


def maintenance_backlog(store: Store, plant_code: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT status, priority, COUNT(*) AS n,"
        " COALESCE(SUM(cost_cents), 0) AS cost_cents FROM work_orders"
        " WHERE plant_code = ? GROUP BY status, priority",
        (plant["code"],),
    )
    open_count = sum(int(r["n"]) for r in rows if r["status"] in ("open", "in_progress", "on_hold"))
    completed_cost = sum(int(r["cost_cents"]) for r in rows if r["status"] == "completed")
    return {
        "plant_code": plant["code"],
        "open_count": open_count,
        "completed_cost_cents": completed_cost,
        "by_status_priority": rows,
    }


def create_incident(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    title: str,
    *,
    severity: str = "minor",
    description: str = "",
    opened_at: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    title = specs.require_text(title, "title")
    severity = specs.require_choice(severity, specs.INCIDENT_SEVERITIES, "severity")
    opened = specs.parse_datetime(opened_at, "opened_at") if opened_at else specs.now_utc()
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("incidents", code):
            raise duplicate("incident", code)
        store.execute(
            "INSERT INTO incidents (code, plant_code, title, severity, status,"
            " description, resolution, opened_at) VALUES (?, ?, ?, ?, 'open', ?, '', ?)",
            (
                code,
                plant["code"],
                title,
                severity,
                description.strip(),
                specs.format_datetime(opened),
            ),
        )
        store.audit(actor, "create", "incident", code, f"{severity}: {title}")
    return get_incident(store, code)


def get_incident(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM incidents WHERE code = ?", (code,))
    if row is None:
        raise not_found("incident", code)
    return row


def list_incidents(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.INCIDENT_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM incidents WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?)"
        " ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'major' THEN 1 ELSE 2 END,"
        " opened_at, code",
        (plant, plant, status, status),
    )


def transition_incident(
    store: Store, actor: str | None, code: str, status: str, resolution: str = ""
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.INCIDENT_STATUSES, "status")
    if status == "closed" and not resolution.strip():
        raise invalid("resolution", "closing an incident requires a resolution")
    with store.transaction():
        incident = get_incident(store, code)
        current = str(incident["status"])
        if status not in _INCIDENT_TRANSITIONS[current]:
            raise invalid_transition("incident", current, status)
        closed_at = specs.format_datetime(specs.now_utc()) if status == "closed" else None
        store.execute(
            "UPDATE incidents SET status = ?,"
            " resolution = CASE WHEN ? != '' THEN ? ELSE resolution END,"
            " closed_at = COALESCE(?, closed_at) WHERE code = ?",
            (status, resolution.strip(), resolution.strip(), closed_at, incident["code"]),
        )
        store.audit(actor, "status", "incident", str(incident["code"]), f"{current}->{status}")
    return get_incident(store, code)
