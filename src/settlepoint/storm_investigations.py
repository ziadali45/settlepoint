"""Dry-weather spill investigations.

A spill with a dry-weather cause (blockage, pump or power failure,
structural failure) is the clearest sign of a network defect, so
each one is investigated as its own case: opened against the
overflow event, owned, due-dated, and closed only with a root
cause and a finding. One live investigation per event; a closed
case can be reopened only by opening a new one, preserving the
history of the first.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs, spill_compliance
from settlepoint.errors import conflict, invalid
from settlepoint.network_overflows import get_overflow
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
STATUSES = ("open", "investigating", "root_cause_found", "action_agreed", "escalated", "closed")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "escalated"),
    "investigating": ("root_cause_found", "escalated"),
    "root_cause_found": ("action_agreed", "closed"),
    "action_agreed": ("closed",),
    "escalated": ("investigating",),
    "closed": (),
}
ROOT_CAUSES = (
    "blockage",
    "pump_failure",
    "power_failure",
    "structural_failure",
    "infiltration",
    "misconnection",
    "capacity",
    "unknown",
)
REGISTRY = entities.Registry("storm_investigations", "storm investigation", "storm_investigation")


def open_investigation(
    store: Store,
    actor: str | None,
    code: str,
    overflow_code: str,
    opened_on: str,
    due_on: str,
    *,
    owner: str = "",
) -> Row:
    """Open a case on one dry-weather spill; wet spills are refused."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    opened = specs.parse_date(opened_on, "opened_on")
    due = specs.parse_date(due_on, "due_on")
    if due < opened:
        raise invalid("due_on", "must not precede opened_on")
    owner_text = specs.optional_text(owner, "owner", max_length=200)

    def check(overflow: Row) -> None:
        if str(overflow["cause"]) not in spill_compliance.DRY_WEATHER_CAUSES:
            raise conflict(f"overflow cause {overflow['cause']} is not a dry-weather cause")
        if opened.isoformat() < str(overflow["started_at"])[:10]:
            raise invalid("opened_on", "must not precede the spill")
        live = store.query_one(
            "SELECT code FROM storm_investigations WHERE overflow_code = ? AND status <> 'closed'",
            (overflow["code"],),
        )
        if live is not None:
            raise conflict(f"overflow already has live investigation {live['code']}")

    return entities.create_child_entity(
        store,
        actor,
        REGISTRY,
        code,
        get_overflow,
        overflow_code,
        "overflow_code",
        {
            "opened_on": opened.isoformat(),
            "owner": owner_text,
            "due_on": due.isoformat(),
            "status": "open",
            "updated_at": specs.format_datetime(specs.now_utc()),
        },
        get_investigation,
        audit_prefix="overflow",
        check=check,
    )


def get_investigation(store: Store, code: str, *, as_of: str | None = None) -> Row:
    row = store.fetch_code("storm_investigations", "storm investigation", code)
    overflow = get_overflow(store, str(row["overflow_code"]))
    today = specs.as_of_day(as_of)
    end = specs.parse_date(str(row["closed_on"]), "closed_on") if row["closed_on"] else today
    opened = specs.parse_date(str(row["opened_on"]), "opened_on")
    return {
        **row,
        "catchment_code": overflow["catchment_code"],
        "cause": overflow["cause"],
        "spill_started_at": overflow["started_at"],
        "age_days": max(0, (end - opened).days),
        "overdue": row["status"] != "closed" and str(row["due_on"]) < today.isoformat(),
        "partial": row["status"] not in ("closed",) and not row["owner"],
    }


def list_investigations(
    store: Store,
    status: str | None = None,
    catchment_code: str | None = None,
    *,
    as_of: str | None = None,
) -> list[Row]:
    wanted = specs.optional_choice(status, STATUSES, "status")
    catchment = specs.optional_code(catchment_code, "catchment")
    rows = store.query_all(
        "SELECT i.code FROM storm_investigations i"
        " JOIN overflow_events o ON o.code = i.overflow_code"
        " WHERE (? IS NULL OR i.status = ?)"
        " AND (? IS NULL OR o.catchment_code = ?)"
        " ORDER BY i.due_on, i.code",
        (wanted, wanted, catchment, catchment),
    )
    return [get_investigation(store, str(row["code"]), as_of=as_of) for row in rows]


def transition_investigation(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    root_cause: str | None = None,
    finding: str | None = None,
    owner: str | None = None,
    closed_on: str | None = None,
) -> Row:
    """Move a case through its states with the evidence each needs.

    Root cause is required to claim one is found, a finding is
    required to close, and closing before the case opened is
    refused. Owner can be reassigned on any transition.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, STATUSES, "status")
    cause = specs.optional_choice(root_cause, ROOT_CAUSES, "root_cause")
    finding_text = specs.optional_text(finding, "finding") if finding is not None else None
    owner_text = specs.optional_text(owner, "owner", max_length=200) if owner is not None else None
    closed = specs.parse_date(closed_on, "closed_on") if closed_on else None
    with store.transaction():
        case = store.fetch_code("storm_investigations", "storm investigation", code)
        current = str(case["status"])
        specs.require_transition("storm investigation", TRANSITIONS, current, target)
        effective_cause = cause or str(case["root_cause"])
        effective_finding = finding_text if finding_text is not None else str(case["finding"])
        if target == "root_cause_found" and not effective_cause:
            raise invalid("root_cause", "required when a root cause is found")
        if target == "closed" and not effective_finding:
            raise invalid("finding", "required to close an investigation")
        if target == "closed" and not effective_cause:
            raise invalid("root_cause", "required to close an investigation")
        if closed is not None and closed.isoformat() < str(case["opened_on"]):
            raise invalid("closed_on", "must not precede opened_on")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "UPDATE storm_investigations SET status = ?, root_cause = ?,"
            " finding = ?, owner = COALESCE(?, owner),"
            " closed_on = CASE WHEN ? = 'closed' THEN COALESCE(?, ?) ELSE closed_on END,"
            " updated_at = ? WHERE code = ?",
            (
                target,
                effective_cause,
                effective_finding,
                owner_text,
                target,
                closed.isoformat() if closed else None,
                now[:10],
                now,
                case["code"],
            ),
        )
        store.audit(
            actor, "status", "storm_investigation", str(case["code"]), f"{current}->{target}"
        )
    return get_investigation(store, code)
