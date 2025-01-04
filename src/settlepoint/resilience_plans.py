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
