"""Adaptation options against current resilience assessments.

An option states kind, exact-cent cost and risk reduction; residual
score and cost per risk point derive on read. Assessments and
exposures live in ``resilience``, plans in ``resilience_plans``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.resilience import (
    _OPTION_SELECT,
    OPTION_KINDS,
    OPTION_REGISTRY,
    OPTION_STATUSES,
    OPTION_TRANSITIONS,
    _option_payload,
    get_assessment,
)
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def create_option(
    store: Store,
    actor: str | None,
    code: str,
    assessment_code: str,
    name: str,
    kind: str,
    cost: str,
    risk_reduction_pct: float,
) -> Row:
    """Propose one adaptation option against a current assessment."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    checked_kind = specs.require_choice(kind, OPTION_KINDS, "kind")
    reduction = specs.require_non_negative(risk_reduction_pct, "risk_reduction_pct")
    if reduction > 100:
        raise invalid("risk_reduction_pct", "must not exceed 100")
    cost_cents = specs.parse_money_cents(cost, "cost")

    with store.transaction():
        assessment = get_assessment(store, assessment_code)
        if assessment["status"] != "current":
            raise conflict("options attach to the current assessment, not a superseded one")
        return entities.create_entity(
            store,
            actor,
            OPTION_REGISTRY,
            code,
            {
                "plant_code": assessment["plant_code"],
                "assessment_code": assessment["code"],
                "name": specs.require_text(name, "name"),
                "kind": checked_kind,
                "cost_cents": cost_cents,
                "risk_reduction_pct": reduction,
                "status": "proposed",
                "implemented_on": None,
            },
            get_option,
            audit_detail=f"assessment={assessment['code']}",
        )


def get_option(store: Store, code: str) -> Row:
    row = store.query_one(_OPTION_SELECT + " WHERE o.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("adaptation option", specs.require_code(code))
    return _option_payload(row)


def set_option_status(
    store: Store, actor: str | None, code: str, status: str, *, implemented_on: str | None = None
) -> Row:
    """Move an option through approval; implementation states its date."""
    actor = require_actor(actor)
    target = specs.require_choice(status, OPTION_STATUSES, "status")
    day = specs.parse_date(implemented_on, "implemented_on").isoformat() if implemented_on else None
    if target == "implemented" and day is None:
        raise invalid("implemented_on", "implementing an option requires its date")
    if target != "implemented" and day is not None:
        raise invalid("implemented_on", "only an implemented option carries a date")
    with store.transaction():
        option = store.fetch_code("adaptation_options", "adaptation option", code)
        specs.require_transition(
            "adaptation option", OPTION_TRANSITIONS, str(option["status"]), target
        )
        store.execute(
            "UPDATE adaptation_options SET status = ?, implemented_on = ? WHERE code = ?",
            (target, day, option["code"]),
        )
        store.audit(actor, "status", "adaptation_option", str(option["code"]), target)
    return get_option(store, str(option["code"]))
