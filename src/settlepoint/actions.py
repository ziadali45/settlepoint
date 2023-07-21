"""Corrective actions: incidents must change something.

Closing an incident without a tracked action invites the same
incident next quarter. Corrective actions carry an owner, a due
date and completion evidence; they may link to the incident that
spawned them. Overdue actions escalate in the summary by owner, and
an incident with open actions is visible rather than quietly
closed-and-forgotten.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "done", "cancelled"),
    "in_progress": ("done", "cancelled"),
    "done": (),
    "cancelled": (),
}


def create_action(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    title: str,
    *,
    owner: str = "",
    due_on: str | None = None,
    incident_code: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    title = specs.require_text(title, "title")
    due = specs.parse_date(due_on, "due_on") if due_on else None
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        incident = None
        if incident_code:
            incident = store.fetch_code("incidents", "incident", incident_code)
            if incident["plant_code"] != plant["code"]:
                raise invalid("incident", "incident belongs to a different plant")
        if store.exists("corrective_actions", code):
            raise duplicate("corrective action", code)
        store.execute(
            "INSERT INTO corrective_actions (code, plant_code, incident_code, title,"
            " owner, due_on, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
            (
                code,
                plant["code"],
                incident["code"] if incident else None,
                title,
                owner.strip(),
                due.isoformat() if due else None,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "corrective_action", code, title)
    return get_action(store, code)


def get_action(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("corrective_actions", "corrective action", code)


def list_actions(
    store: Store, plant_code: str | None = None, status: str | None = None, owner: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.require_choice(status, specs.ACTION_STATUSES, "status") if status else None
    return store.query_all(
        "SELECT * FROM corrective_actions"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " AND (? IS NULL OR owner = ?)"
        " ORDER BY due_on IS NULL, due_on, code",
        (plant, plant, checked, checked, owner, owner),
    )


def transition_action(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    evidence: str = "",
    on_date: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.ACTION_STATUSES, "status")
    day = specs.as_of_day(on_date)
    if status == "done" and not evidence.strip():
        raise invalid("evidence", "completing an action requires evidence")
    with store.transaction():
        action = get_action(store, code)
        current = str(action["status"])
        specs.require_transition("corrective action", _TRANSITIONS, current, status)
        store.execute(
            "UPDATE corrective_actions SET status = ?, completed_on = ?,"
            " evidence = CASE WHEN ? != '' THEN ? ELSE evidence END WHERE code = ?",
            (
                status,
                day.isoformat() if status == "done" else action["completed_on"],
                evidence.strip(),
                evidence.strip(),
                action["code"],
            ),
        )
        store.audit(
            actor, "status", "corrective_action", str(action["code"]), f"{current}->{status}"
        )
    return get_action(store, code)


def action_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Open/overdue actions by owner; incidents still carrying actions."""
    plant = specs.optional_code(plant_code, "plant")
    day = specs.as_of_day(as_of)
    rows = list_actions(store, plant)
    open_rows = [row for row in rows if row["status"] in ("open", "in_progress")]
    overdue = [row for row in open_rows if row["due_on"] and str(row["due_on"]) < day.isoformat()]
    by_owner: dict[str, int] = {}
    for row in overdue:
        owner = str(row["owner"]) or "(unassigned)"
        by_owner[owner] = by_owner.get(owner, 0) + 1
    incidents_with_open = sorted(
        {str(row["incident_code"]) for row in open_rows if row["incident_code"]}
    )
    return {
        "plant_code": plant,
        "as_of": day.isoformat(),
        "actions": len(rows),
        "open": len(open_rows),
        "overdue": len(overdue),
        "overdue_codes": [row["code"] for row in overdue],
        "overdue_by_owner": by_owner,
        "unassigned_open": sum(1 for row in open_rows if not row["owner"]),
        "incidents_with_open_actions": incidents_with_open,
        "done": sum(1 for row in rows if row["status"] == "done"),
    }
