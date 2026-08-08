"""Recalibration tasks for hydraulic models.

Recalibration tasks track the obligation to re-confront a model
with field evidence, whether from its stated interval, a failed
verification, network change or new development. Parameter
adjustments stay in ``hydro_cal_adjustments``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import hydro_cal, queries, specs
from settlepoint.errors import conflict, duplicate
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
        model = hydro_cal.get_model(store, model_code)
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
    return queries.code_row(store, _RECAL_SELECT + " WHERE r.code = ?", "recalibration task", code)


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
