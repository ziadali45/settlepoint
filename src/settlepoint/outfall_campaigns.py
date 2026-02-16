"""Outfall maintenance campaigns and their tasks.

A campaign is planned work on one outfall -- diffuser
cleaning, a port repair, a condition survey -- with an owner
and a stated window, following the shared campaign lifecycle
(planned, active, complete or cancelled). Tasks break the
campaign into owned, dated pieces; a campaign cannot complete
while tasks are still open, so the record never claims work
finished that its own task list contradicts.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, outfall, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
CAMPAIGN_KINDS = ("cleaning", "inspection", "repair", "survey", "other")
CAMPAIGN_STATUSES = specs.CAMPAIGN_STATUSES
TASK_STATUSES = ("open", "in_progress", "complete", "cancelled")
TASK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("in_progress", "complete", "cancelled"),
    "in_progress": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
CAMPAIGN_REGISTRY = entities.Registry("outfall_campaigns", "outfall campaign", "outfall_campaign")
TASK_REGISTRY = entities.Registry(
    "outfall_campaign_tasks", "outfall campaign task", "outfall_campaign_task"
)

_SELECT = (
    "SELECT c.*, o.plant_code FROM outfall_campaigns c JOIN outfalls o ON o.code = c.outfall_code"
)
_TASK_SELECT = (
    "SELECT t.*, c.outfall_code, c.status AS campaign_status,"
    " o.plant_code FROM outfall_campaign_tasks t"
    " JOIN outfall_campaigns c ON c.code = t.campaign_code"
    " JOIN outfalls o ON o.code = c.outfall_code"
)


def _task_counts(store: Store) -> dict[str, Row]:
    return {
        str(row["campaign_code"]): row
        for row in store.query_all(
            "SELECT campaign_code, COUNT(*) AS tasks,"
            " SUM(status IN ('open', 'in_progress')) AS open_tasks,"
            " SUM(status = 'complete') AS complete_tasks"
            " FROM outfall_campaign_tasks GROUP BY campaign_code"
        )
    }


def _dress_campaign(campaign: Row, counts: Row | None) -> Row:
    tasks = int(counts["tasks"]) if counts else 0
    complete = int(counts["complete_tasks"] or 0) if counts else 0
    return {
        **campaign,
        "tasks": tasks,
        "open_tasks": int(counts["open_tasks"] or 0) if counts else 0,
        "complete_tasks": complete,
        "task_completion_pct": round(100.0 * complete / tasks, 2) if tasks else None,
    }


def get_campaign(store: Store, code: str) -> Row:
    campaign = queries.code_row(store, _SELECT + " WHERE c.code = ?", "outfall campaign", code)
    return _dress_campaign(campaign, _task_counts(store).get(str(campaign["code"])))


def create_campaign(
    store: Store,
    actor: str | None,
    code: str,
    outfall_code: str,
    campaign_name: str,
    campaign_kind: str,
    campaign_owner: str,
    campaign_starts_on: str,
    campaign_ends_on: str,
) -> Row:
    """Plan one maintenance campaign on a live outfall."""
    starts = specs.parse_date(campaign_starts_on, "starts_on")
    ends = specs.parse_date(campaign_ends_on, "ends_on")
    if ends < starts:
        raise invalid("ends_on", "must not precede starts_on")
    values = {
        "name": specs.require_text(campaign_name, "name"),
        "kind": specs.require_choice(campaign_kind, CAMPAIGN_KINDS, "kind"),
        "owner": specs.require_text(campaign_owner, "owner"),
        "starts_on": starts.isoformat(),
        "ends_on": ends.isoformat(),
        "status": "planned",
    }

    def _live(parent: Row) -> None:
        if parent["status"] == "decommissioned":
            raise conflict(f"outfall {parent['code']} is decommissioned")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        CAMPAIGN_REGISTRY,
        specs.require_code(code),
        outfall.get_outfall,
        outfall_code,
        "outfall_code",
        values,
        get_campaign,
        audit_prefix="outfall",
        check=_live,
    )


def list_campaigns(
    store: Store,
    outfall_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    outfall_filter = specs.optional_code(outfall_code, "outfall")
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, CAMPAIGN_STATUSES, "status")
    rows = store.query_all(
        _SELECT + " WHERE (? IS NULL OR c.outfall_code = ?) AND (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR c.status = ?) ORDER BY c.starts_on, c.code",
        (outfall_filter, outfall_filter, plant, plant, wanted, wanted),
    )
    counts = _task_counts(store)
    return [_dress_campaign(row, counts.get(str(row["code"]))) for row in rows]


def set_campaign_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a campaign; completing refuses while tasks are open."""
    actor = require_actor(actor)
    target = specs.require_choice(status, CAMPAIGN_STATUSES, "status")
    with store.transaction():
        campaign = get_campaign(store, code)
        specs.require_transition(
            "outfall campaign", specs.CAMPAIGN_TRANSITIONS, str(campaign["status"]), target
        )
        if target == "complete" and int(campaign["open_tasks"]) > 0:
            raise conflict(
                f"outfall campaign {campaign['code']} still has {campaign['open_tasks']} open tasks"
            )
        store.execute(
            "UPDATE outfall_campaigns SET status = ? WHERE code = ?", (target, campaign["code"])
        )
        store.audit(actor, "status", "outfall_campaign", str(campaign["code"]), target)
    return get_campaign(store, str(campaign["code"]))


def get_task(store: Store, code: str) -> Row:
    return queries.code_row(
        store, _TASK_SELECT + " WHERE t.code = ?", "outfall campaign task", code
    )


def create_task(
    store: Store,
    actor: str | None,
    code: str,
    campaign_code: str,
    task_title: str,
    task_owner: str,
    task_due_on: str,
) -> Row:
    """Add one owned, dated task inside a live campaign window."""
    due = specs.parse_date(task_due_on, "due_on")
    values = {
        "title": specs.require_text(task_title, "title"),
        "owner": specs.require_text(task_owner, "owner"),
        "due_on": due.isoformat(),
        "status": "open",
        "completed_on": None,
    }

    def _live(campaign: Row) -> None:
        if campaign["status"] in ("complete", "cancelled"):
            raise conflict(f"outfall campaign {campaign['code']} is {campaign['status']}")
        if not str(campaign["starts_on"]) <= due.isoformat() <= str(campaign["ends_on"]):
            raise invalid("due_on", "must fall inside the campaign window")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        TASK_REGISTRY,
        specs.require_code(code),
        get_campaign,
        campaign_code,
        "campaign_code",
        values,
        get_task,
        audit_prefix="campaign",
        check=_live,
    )


def list_tasks(
    store: Store, campaign_code: str | None = None, status: str | None = None
) -> list[Row]:
    campaign = specs.optional_code(campaign_code, "campaign")
    wanted = specs.optional_choice(status, TASK_STATUSES, "status")
    return store.query_all(
        _TASK_SELECT + " WHERE (? IS NULL OR t.campaign_code = ?) AND (? IS NULL OR t.status = ?)"
        " ORDER BY t.due_on, t.code",
        (campaign, campaign, wanted, wanted),
    )


def set_task_status(
    store: Store, actor: str | None, code: str, status: str, *, task_completed_on: str | None = None
) -> Row:
    """Move a task; completing stamps its completion date."""
    actor = require_actor(actor)
    target = specs.require_choice(status, TASK_STATUSES, "status")
    with store.transaction():
        task = get_task(store, code)
        specs.require_transition(
            "outfall campaign task", TASK_TRANSITIONS, str(task["status"]), target
        )
        if target == "complete":
            completed = (
                specs.parse_date(task_completed_on, "completed_on")
                if task_completed_on
                else specs.as_of_day(None)
            )
            store.execute(
                "UPDATE outfall_campaign_tasks SET status = ?, completed_on = ? WHERE code = ?",
                (target, completed.isoformat(), task["code"]),
            )
        else:
            store.execute(
                "UPDATE outfall_campaign_tasks SET status = ? WHERE code = ?",
                (target, task["code"]),
            )
        store.audit(actor, "status", "outfall_campaign_task", str(task["code"]), target)
    return get_task(store, str(task["code"]))
