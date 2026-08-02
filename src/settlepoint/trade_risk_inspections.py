"""Trade-effluent risk inspections: due list, recording, lookup.

Scoring, bands, history and the watchlist stay in ``trade_risk``;
this module owns the inspections that follow from an assessment's
inspection interval.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import invalid, not_found
from settlepoint.store import Store, require_actor
from settlepoint.trade_risk import LATEST_ASSESSMENT_SELECT, assessment_payload, get_assessment

Row = dict[str, Any]
INSPECTION_OUTCOMES = ("satisfactory", "advisory", "enforcement")
INSPECTION_REGISTRY = entities.Registry(
    "trade_risk_inspections", "trade risk inspection", "trade_risk_inspection"
)


def due_inspections(store: Store, as_of: str | None = None, plant_code: str | None = None) -> Row:
    """Latest assessments whose inspection date has arrived.

    An assessment stops being due once an inspection is recorded
    against it on or after its assessment date.
    """
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        LATEST_ASSESSMENT_SELECT + " AND (? IS NULL OR c.plant_code = ?)"
        " AND a.next_inspection_on <= ?"
        " AND NOT EXISTS (SELECT 1 FROM trade_risk_inspections i"
        "  WHERE i.assessment_code = a.code AND i.inspected_on >= a.assessed_on)"
        " ORDER BY a.next_inspection_on, a.total_score DESC",
        (plant, plant, day.isoformat()),
    )
    entries = [
        {
            **assessment_payload(row),
            "days_overdue": (day - specs.parse_date(str(row["next_inspection_on"]), "due")).days,
        }
        for row in rows
    ]
    return {"as_of": day.isoformat(), "plant_code": plant, "due": entries, "partial": not entries}


def record_inspection(
    store: Store,
    actor: str | None,
    code: str,
    assessment_code: str,
    inspected_on: str,
    outcome: str,
    *,
    findings: str = "",
) -> Row:
    """Record an inspection against one risk assessment."""
    day = specs.parse_date(inspected_on, "inspected_on")
    checked_outcome = specs.require_choice(outcome, INSPECTION_OUTCOMES, "outcome")
    if checked_outcome == "enforcement" and not findings.strip():
        raise invalid("findings", "an enforcement inspection states its findings")

    def not_before_assessment(assessment: Row) -> None:
        if day.isoformat() < str(assessment["assessed_on"]):
            raise invalid("inspected_on", "must not precede the assessment")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        INSPECTION_REGISTRY,
        specs.require_code(code),
        get_assessment,
        assessment_code,
        "assessment_code",
        {
            "inspected_on": day.isoformat(),
            "outcome": checked_outcome,
            "findings": specs.optional_text(findings, "findings"),
        },
        get_inspection,
        audit_prefix="assessment",
        check=not_before_assessment,
    )


def get_inspection(store: Store, code: str) -> Row:
    row = store.query_one(
        "SELECT i.*, a.consent_code, a.band, a.total_score FROM trade_risk_inspections i"
        " JOIN trade_risk_assessments a ON a.code = i.assessment_code WHERE i.code = ?",
        (specs.require_code(code),),
    )
    if row is None:
        raise not_found("trade risk inspection", specs.require_code(code))
    return row


def list_inspections(
    store: Store, consent_code: str | None = None, outcome: str | None = None
) -> list[Row]:
    consent = specs.optional_code(consent_code, "consent")
    checked = specs.optional_choice(outcome, INSPECTION_OUTCOMES, "outcome")
    return store.query_all(
        "SELECT i.*, a.consent_code, a.band, a.total_score FROM trade_risk_inspections i"
        " JOIN trade_risk_assessments a ON a.code = i.assessment_code"
        " WHERE (? IS NULL OR a.consent_code = ?) AND (? IS NULL OR i.outcome = ?)"
        " ORDER BY i.inspected_on DESC, i.code",
        (consent, consent, checked, checked),
    )
