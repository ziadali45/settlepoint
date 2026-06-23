"""Adaptation options against current resilience assessments.

An option states kind, exact-cent cost and risk reduction; residual
score and cost per risk point derive on read. Assessments and
exposures live in ``resilience``, plans in ``resilience_plans``.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.resilience import get_assessment, residual_score, risk_band
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
OPTION_KINDS = (
    "barrier",
    "raise",
    "relocate",
    "cooling",
    "backup_power",
    "drainage",
    "redundancy",
    "other",
)
OPTION_STATUSES = ("proposed", "approved", "funded", "implemented", "rejected")
OPTION_TRANSITIONS = {
    "proposed": ("approved", "rejected"),
    "approved": ("funded", "rejected"),
    "funded": ("implemented", "rejected"),
    "implemented": (),
    "rejected": (),
}
OPTION_REGISTRY = entities.Registry("adaptation_options", "adaptation option", "adaptation_option")

_OPTION_SELECT = (
    "SELECT o.*, a.risk_score AS assessment_score, a.risk_band AS assessment_band,"
    " a.asset_code AS asset_code FROM adaptation_options o"
    " JOIN resilience_assessments a ON a.code = o.assessment_code"
)


def _option_payload(row: Row) -> Row:
    score = int(row["assessment_score"])
    reduction = float(row["risk_reduction_pct"])
    residual = residual_score(score, reduction)
    points = Decimal(score) * Decimal(str(reduction)) / Decimal(100)
    per_point = (
        int(
            (Decimal(int(row["cost_cents"])) / points).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if points > 0
        else None
    )
    return {
        **row,
        "cost": specs.format_money(int(row["cost_cents"])),
        "residual_score": residual,
        "residual_band": risk_band(int(residual))
        if residual == int(residual)
        else risk_band(int(residual) + 1),
        "risk_points_reduced": float(points),
        "cost_cents_per_point": per_point,
    }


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


def list_options(
    store: Store,
    plant_code: str | None = None,
    assessment_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[Row]:
    """Options cheapest per risk point first, unpriced reductions last."""
    plant = specs.optional_code(plant_code, "plant")
    assessment = specs.optional_code(assessment_code, "assessment")
    checked_status = specs.optional_choice(status, OPTION_STATUSES, "status")
    checked_kind = specs.optional_choice(kind, OPTION_KINDS, "kind")
    rows = store.query_all(
        _OPTION_SELECT + " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR o.assessment_code = ?)"
        " AND (? IS NULL OR o.status = ?) AND (? IS NULL OR o.kind = ?)"
        " ORDER BY o.plant_code, o.code",
        (
            plant,
            plant,
            assessment,
            assessment,
            checked_status,
            checked_status,
            checked_kind,
            checked_kind,
        ),
    )
    payloads = [_option_payload(row) for row in rows]
    return sorted(
        payloads,
        key=lambda item: (
            item["cost_cents_per_point"] is None,
            item["cost_cents_per_point"] or 0,
            str(item["code"]),
        ),
    )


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
