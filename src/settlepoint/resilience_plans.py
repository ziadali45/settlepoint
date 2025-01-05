"""Resilience plans and their prioritised adaptation actions.

A plan gathers adaptation options (see ``resilience``) into a
funded programme for one plant and horizon year. Actions carry a
priority (1 highest), a due date and an owner; an action may link
the option it delivers, in which case its cost defaults to the
option cost. Overdue is judged against an explicit as-of date so
reports stay reproducible.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PLAN_STATUSES = ("draft", "active", "completed", "archived")
PLAN_TRANSITIONS = {
    "draft": ("active", "archived"),
    "active": ("completed", "archived"),
    "completed": ("archived",),
    "archived": (),
}
ACTION_STATUSES = ("pending", "in_progress", "done", "deferred")
ACTION_TRANSITIONS = {
    "pending": ("in_progress", "done", "deferred"),
    "in_progress": ("done", "deferred"),
    "deferred": ("pending", "in_progress"),
    "done": (),
}
PLAN_REGISTRY = entities.Registry("resilience_plans", "resilience plan", "resilience_plan")
ACTION_REGISTRY = entities.Registry(
    "resilience_plan_actions", "resilience action", "resilience_action"
)


def create_plan(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    horizon_year: int,
    *,
    budget: str = "0",
) -> Row:
    """Open a draft resilience plan for one plant and horizon."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        PLAN_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "horizon_year": specs.require_int_between(horizon_year, "horizon_year", 2000, 2200),
            "budget_cents": specs.parse_money_cents(budget, "budget"),
            "status": "draft",
        },
        get_plan,
    )


_PLAN_SELECT = (
    "SELECT p.*, pl.name AS plant_name,"
    " (SELECT COUNT(*) FROM resilience_plan_actions a WHERE a.plan_code = p.code)"
    "  AS actions,"
    " (SELECT COUNT(*) FROM resilience_plan_actions a"
    "  WHERE a.plan_code = p.code AND a.status = 'done') AS done_actions,"
    " (SELECT COALESCE(SUM(a.cost_cents), 0) FROM resilience_plan_actions a"
    "  WHERE a.plan_code = p.code AND a.status <> 'deferred') AS committed_cents"
    " FROM resilience_plans p JOIN plants pl ON pl.code = p.plant_code"
)


def _plan_payload(row: Row) -> Row:
    budget = int(row["budget_cents"])
    committed = int(row["committed_cents"])
    actions = int(row["actions"])
    return {
        **row,
        "budget": specs.format_money(budget),
        "committed": specs.format_money(committed),
        "headroom_cents": budget - committed,
        "over_budget": committed > budget,
        "completion_pct": round(100.0 * int(row["done_actions"]) / actions, 1) if actions else None,
    }


def get_plan(store: Store, code: str) -> Row:
    row = store.query_one(_PLAN_SELECT + " WHERE p.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("resilience plan", specs.require_code(code))
    return _plan_payload(row)


def list_plans(store: Store, plant_code: str | None = None, status: str | None = None) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    checked_status = specs.optional_choice(status, PLAN_STATUSES, "status")
    rows = store.query_all(
        _PLAN_SELECT + " WHERE (? IS NULL OR p.plant_code = ?) AND (? IS NULL OR p.status = ?)"
        " ORDER BY p.plant_code, p.horizon_year, p.code",
        (plant, plant, checked_status, checked_status),
    )
    return [_plan_payload(row) for row in rows]


def set_plan_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Activate, complete or archive a plan; completion needs no open work."""
    actor = require_actor(actor)
    target = specs.require_choice(status, PLAN_STATUSES, "status")
    with store.transaction():
        plan = store.fetch_code("resilience_plans", "resilience plan", code)
        specs.require_transition("resilience plan", PLAN_TRANSITIONS, str(plan["status"]), target)
        if target == "completed":
            open_actions = store.query_one_required(
                "SELECT COUNT(*) AS n FROM resilience_plan_actions"
                " WHERE plan_code = ? AND status IN ('pending', 'in_progress')",
                (plan["code"],),
            )
            if int(open_actions["n"]):
                raise conflict("a plan with open actions cannot complete")
        store.execute(
            "UPDATE resilience_plans SET status = ? WHERE code = ?", (target, plan["code"])
        )
        store.audit(actor, "status", "resilience_plan", str(plan["code"]), target)
    return get_plan(store, str(plan["code"]))


_ACTION_SELECT = (
    "SELECT a.*, p.plant_code AS plant_code, p.status AS plan_status,"
    " o.name AS option_name FROM resilience_plan_actions a"
    " JOIN resilience_plans p ON p.code = a.plan_code"
    " LEFT JOIN adaptation_options o ON o.code = a.option_code"
)


def _action_payload(row: Row, as_of: str) -> Row:
    overdue = str(row["status"]) in ("pending", "in_progress") and str(row["due_on"]) < as_of
    return {
        **row,
        "cost": specs.format_money(int(row["cost_cents"])),
        "overdue": overdue,
        "as_of": as_of,
    }


def add_action(
    store: Store,
    actor: str | None,
    code: str,
    plan_code: str,
    title: str,
    priority: int,
    due_on: str,
    *,
    option_code: str | None = None,
    owner: str = "",
    cost: str | None = None,
) -> Row:
    """Add one prioritised action to a draft or active plan."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    checked_priority = specs.require_int_between(priority, "priority", 1, 5)
    due = specs.parse_date(due_on, "due_on").isoformat()
    with store.transaction():
        plan = store.fetch_code("resilience_plans", "resilience plan", plan_code)
        if plan["status"] not in ("draft", "active"):
            raise conflict(f"a {plan['status']} plan cannot take new actions")
        option = None
        if option_code is not None:
            option = store.fetch_code("adaptation_options", "adaptation option", option_code)
            if option["plant_code"] != plan["plant_code"]:
                raise conflict("option belongs to another plant than the plan")
            if option["status"] == "rejected":
                raise conflict("a rejected option cannot be planned")
        if cost is not None:
            cost_cents = specs.parse_money_cents(cost, "cost")
        elif option is not None:
            cost_cents = int(option["cost_cents"])
        else:
            cost_cents = 0
        return entities.create_entity(
            store,
            actor,
            ACTION_REGISTRY,
            code,
            {
                "plan_code": plan["code"],
                "option_code": option["code"] if option else None,
                "title": specs.require_text(title, "title"),
                "priority": checked_priority,
                "due_on": due,
                "owner": specs.optional_text(owner, "owner", max_length=200),
                "cost_cents": cost_cents,
                "status": "pending",
                "completed_on": None,
            },
            lambda s, c: get_action(s, c),
            audit_detail=f"plan={plan['code']} priority={checked_priority}",
        )


def get_action(store: Store, code: str, as_of: str | None = None) -> Row:
    day = specs.as_of_day(as_of).isoformat()
    row = store.query_one(_ACTION_SELECT + " WHERE a.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("resilience action", specs.require_code(code))
    return _action_payload(row, day)


def list_actions(
    store: Store,
    plan_code: str | None = None,
    status: str | None = None,
    as_of: str | None = None,
    overdue_only: bool = False,
) -> list[Row]:
    """Actions priority-first, then by due date, with overdue flags."""
    day = specs.as_of_day(as_of).isoformat()
    plan = specs.optional_code(plan_code, "plan")
    checked_status = specs.optional_choice(status, ACTION_STATUSES, "status")
    rows = store.query_all(
        _ACTION_SELECT + " WHERE (? IS NULL OR a.plan_code = ?) AND (? IS NULL OR a.status = ?)"
        " ORDER BY a.priority, a.due_on, a.code",
        (plan, plan, checked_status, checked_status),
    )
    payloads = [_action_payload(row, day) for row in rows]
    return [item for item in payloads if item["overdue"]] if overdue_only else payloads


def set_action_status(
    store: Store, actor: str | None, code: str, status: str, *, completed_on: str | None = None
) -> Row:
    """Move an action through delivery; done states its completion date."""
    actor = require_actor(actor)
    target = specs.require_choice(status, ACTION_STATUSES, "status")
    day = specs.parse_date(completed_on, "completed_on").isoformat() if completed_on else None
    if target == "done" and day is None:
        raise conflict("completing an action requires its completion date")
    if target != "done" and day is not None:
        raise conflict("only a done action carries a completion date")
    with store.transaction():
        action = store.fetch_code("resilience_plan_actions", "resilience action", code)
        specs.require_transition(
            "resilience action", ACTION_TRANSITIONS, str(action["status"]), target
        )
        store.execute(
            "UPDATE resilience_plan_actions SET status = ?, completed_on = ? WHERE code = ?",
            (target, day, action["code"]),
        )
        store.audit(actor, "status", "resilience_action", str(action["code"]), target)
    return get_action(store, str(action["code"]))
