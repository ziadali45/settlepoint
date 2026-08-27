"""Recalibration tasks for hydraulic models.

Recalibration tasks track the obligation to re-confront a model
with field evidence, whether from its stated interval, a failed
verification, network change or new development. Parameter
adjustments stay in ``hydro_cal_adjustments``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.hydro_cal import get_model
from settlepoint.hydro_cal_events import get_event
from settlepoint.queries import code_row
from settlepoint.store import Store, require_actor

Row = dict[str, Any]

RECAL_REASONS = (
    "interval",
    "verification_failure",
    "network_change",
    "new_development",
    "monitor_evidence",
)
RECAL_PRIORITIES = ("low", "normal", "high", "urgent")
RECAL_STATUSES = ("open", "scheduled", "complete", "cancelled")
RECAL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("scheduled", "complete", "cancelled"),
    "scheduled": ("open", "complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}

_RECAL_SELECT = (
    "SELECT r.*, m.catchment_code, c.plant_code FROM hydro_cal_recalibrations r"
    " JOIN hydro_cal_models m ON m.code = r.model_code"
    " JOIN catchments c ON c.code = m.catchment_code"
)


def create_recalibration(
    store: Store,
    actor: str | None,
    code: str,
    model_code: str,
    recal_due_on: str,
    recal_reason: str,
    recal_owner: str,
    *,
    recal_priority: str = "normal",
) -> Row:
    """Open a recalibration obligation for one model."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    values: dict[str, Any] = {
        "due_on": specs.parse_date(recal_due_on, "due_on").isoformat(),
        "reason": specs.require_choice(recal_reason, RECAL_REASONS, "reason"),
        "owner": specs.require_text(recal_owner, "owner", max_length=128),
        "priority": specs.require_choice(recal_priority, RECAL_PRIORITIES, "priority"),
        "status": "open",
        "completion_event_code": None,
        "completed_on": None,
    }
    with store.transaction():
        model = get_model(store, model_code)
        if model["status"] == "retired":
            raise conflict(f"hydraulic model {model['code']} is retired")
        if store.exists("hydro_cal_recalibrations", code):
            raise duplicate("recalibration task", code)
        store.insert_row(
            "hydro_cal_recalibrations",
            {
                "code": code,
                "model_code": model["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "hydro_cal_recalibration", code, f"model={model['code']}")
    return get_recalibration(store, code)


def get_recalibration(store: Store, code: str) -> Row:
    return code_row(store, _RECAL_SELECT + " WHERE r.code = ?", "recalibration task", code)


def list_recalibrations(
    store: Store, model_code: str | None = None, status: str | None = None
) -> list[Row]:
    model = specs.optional_code(model_code, "model")
    wanted = specs.optional_choice(status, RECAL_STATUSES, "status")
    return store.query_all(
        _RECAL_SELECT + " WHERE (? IS NULL OR r.model_code = ?) AND (? IS NULL OR r.status = ?)"
        " ORDER BY r.due_on, r.code",
        (model, model, wanted, wanted),
    )


def set_recalibration_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    recal_completion_event_code: str | None = None,
    recal_completed_on: str | None = None,
) -> Row:
    """Move a recalibration task; completion needs real evidence.

    Completing requires an accepted calibration event for the
    same model: a task closed on paperwork alone would reset the
    recalibration clock without the model meeting any new data.
    The completion date defaults to that event's end date.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, RECAL_STATUSES, "status")
    completed = (
        specs.parse_date(recal_completed_on, "completed_on").isoformat()
        if recal_completed_on
        else None
    )
    with store.transaction():
        task = get_recalibration(store, code)
        current = str(task["status"])
        specs.require_transition("recalibration task", RECAL_TRANSITIONS, current, target)
        event_code: str | None = None
        if target == "complete":
            if not recal_completion_event_code:
                raise invalid("completion_event_code", "required to complete a recalibration")
            event = get_event(store, recal_completion_event_code)
            if event["model_code"] != task["model_code"]:
                raise invalid("completion_event_code", "event belongs to a different model")
            if event["kind"] != "calibration" or event["status"] != "accepted":
                raise conflict("completion event must be an accepted calibration event")
            event_code = str(event["code"])
            completed = completed or str(event["ended_on"])
        elif recal_completion_event_code or completed:
            raise invalid("completion_event_code", "only completion takes an event/date")
        store.execute(
            "UPDATE hydro_cal_recalibrations SET status = ?,"
            " completion_event_code = ?, completed_on = ? WHERE code = ?",
            (target, event_code, completed, task["code"]),
        )
        store.audit(
            actor, "status", "hydro_cal_recalibration", str(task["code"]), f"{current}->{target}"
        )
    return get_recalibration(store, str(task["code"]))
