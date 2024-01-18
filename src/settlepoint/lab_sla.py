"""Laboratory sample turnaround service levels.

A result that arrives after the decision it was meant to inform
is a breach, however accurate it is. Policies state the
turnaround hours owed per plant and priority from an effective
date; receiving a sample snapshots the policy in force that day
into a due time, so later policy changes never move a deadline
already promised. Jobs move received -> in_analysis -> reported
(or cancelled from either open state), and every verdict is
measured against the snapshotted due time.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

TRANSITIONS: dict[str, tuple[str, ...]] = {
    "received": ("in_analysis", "cancelled"),
    "in_analysis": ("reported", "cancelled"),
    "reported": (),
    "cancelled": (),
}
OPEN_STATUSES = ("received", "in_analysis")


def create_policy(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    priority: str,
    turnaround_hours: float,
    effective_from: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    priority = specs.require_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    hours = specs.require_positive(turnaround_hours, "turnaround_hours")
    if hours > 24 * 90:
        raise invalid("turnaround_hours", "must be at most 2160 (90 days)")
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("lab_sla_policies", code):
            raise duplicate("lab SLA policy", code)
        store.execute(
            "INSERT INTO lab_sla_policies (code, plant_code, name,"
            " turnaround_hours, priority, effective_from, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                name,
                hours,
                priority,
                day,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "lab_sla_policy", code, str(plant["code"]))
    return store.fetch_code("lab_sla_policies", "lab SLA policy", code)


def list_policies(
    store: Store, plant_code: str | None = None, priority: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    level = specs.optional_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    return store.query_all(
        "SELECT * FROM lab_sla_policies"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR priority = ?)"
        " ORDER BY plant_code, priority, effective_from, code",
        (plant, plant, level, level),
    )


def policy_in_force(
    store: Store, plant_code: str, priority: str, on_date: str
) -> dict[str, Any] | None:
    """Latest policy effective on or before a date, for one priority."""
    level = specs.require_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    day = specs.parse_date(on_date, "on_date").isoformat()
    plant = plants.get_plant(store, plant_code)
    return store.query_one(
        "SELECT * FROM lab_sla_policies WHERE plant_code = ? AND priority = ?"
        " AND effective_from <= ? ORDER BY effective_from DESC, code DESC LIMIT 1",
        (plant["code"], level, day),
    )
