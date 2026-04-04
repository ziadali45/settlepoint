"""Parameter adjustments and recalibration tasks.

An adjustment is a stated before/after change to one model
parameter (Manning roughness, infiltration rate, runoff
coefficient), optionally tied to the accepted calibration event
that justified it. Verification events can never justify an
adjustment: tuning on the hold-out set would destroy the very
independence verification exists for. Applying a catchment-scope
adjustment updates the model register in the same transaction,
and only when the recorded before value still matches the
register, so a stale proposal cannot overwrite a newer decision.
Recalibration tasks track the obligation to re-confront a model
with field evidence, whether from its stated interval, a failed
verification, network change or new development.
"""

from __future__ import annotations

from typing import Any

from settlepoint import hydro_cal, queries, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PARAMETERS = ("roughness_n", "infiltration_mm_day", "runoff_coefficient")
PARAMETER_UNITS = {
    "roughness_n": "Manning n",
    "infiltration_mm_day": "mm/day",
    "runoff_coefficient": "fraction",
}
# parameter -> (model column, maximum, zero allowed)
_PARAMETER_RULES: dict[str, tuple[str, float, bool]] = {
    "roughness_n": ("base_roughness_n", hydro_cal.ROUGHNESS_N_MAX, False),
    "infiltration_mm_day": ("infiltration_mm_day", hydro_cal.INFILTRATION_MAX_MM_DAY, True),
    "runoff_coefficient": ("runoff_coefficient", 1.0, False),
}
SCOPES = ("catchment", "subcatchment", "pipe_group")
ADJUSTMENT_STATUSES = ("proposed", "applied", "rejected")
ADJUSTMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "proposed": ("applied", "rejected"),
    "applied": (),
    "rejected": (),
}
_ADJUSTMENT_SELECT = (
    "SELECT a.*, m.catchment_code, c.plant_code FROM hydro_cal_adjustments a"
    " JOIN hydro_cal_models m ON m.code = a.model_code"
    " JOIN catchments c ON c.code = m.catchment_code"
)


def _parameter_value(parameter: str, value: float, field: str) -> float:
    _column, maximum, zero_allowed = _PARAMETER_RULES[parameter]
    if zero_allowed:
        checked = specs.require_non_negative(value, field)
        if checked > maximum:
            raise invalid(field, f"must be at most {maximum:g}")
        return checked
    return specs.require_positive_at_most(value, field, maximum)


def _dress_adjustment(row: Row) -> Row:
    before = float(row["before_value"])
    after = float(row["after_value"])
    return {
        **row,
        "unit": PARAMETER_UNITS[str(row["parameter"])],
        "change": round(after - before, 6),
        "change_pct": round(100.0 * (after - before) / before, 2) if before else None,
    }


def create_adjustment(
    store: Store,
    actor: str | None,
    code: str,
    model_code: str,
    adjustment_parameter: str,
    adjustment_scope: str,
    adjustment_before_value: float,
    adjustment_after_value: float,
    adjustment_reason: str,
    adjustment_effective_on: str,
    *,
    adjustment_event_code: str | None = None,
    adjustment_scope_ref: str = "",
) -> Row:
    """Propose one parameter change with before/after values."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    parameter = specs.require_choice(adjustment_parameter, PARAMETERS, "parameter")
    scope = specs.require_choice(adjustment_scope, SCOPES, "scope")
    scope_ref = adjustment_scope_ref.strip()
    if scope == "catchment" and scope_ref:
        raise invalid("scope_ref", "must be blank for catchment scope")
    if scope != "catchment":
        scope_ref = specs.require_text(scope_ref, "scope_ref", max_length=128)
    before = _parameter_value(parameter, adjustment_before_value, "before_value")
    after = _parameter_value(parameter, adjustment_after_value, "after_value")
    if before == after:
        raise invalid("after_value", "must differ from before_value")
    values: dict[str, Any] = {
        "parameter": parameter,
        "scope": scope,
        "scope_ref": scope_ref,
        "before_value": before,
        "after_value": after,
        "reason": specs.require_text(adjustment_reason, "reason"),
        "effective_on": specs.parse_date(adjustment_effective_on, "effective_on").isoformat(),
        "status": "proposed",
    }
    with store.transaction():
        model = hydro_cal.get_model(store, model_code)
        if model["status"] == "retired":
            raise conflict(f"hydraulic model {model['code']} is retired")
        event_code = _check_basis_event(store, model, adjustment_event_code)
        if store.exists("hydro_cal_adjustments", code):
            raise duplicate("hydro calibration adjustment", code)
        store.insert_row(
            "hydro_cal_adjustments",
            {
                "code": code,
                "model_code": model["code"],
                "event_code": event_code,
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(
            actor, "propose", "hydro_cal_adjustment", code, f"{parameter} {before}->{after}"
        )
    return get_adjustment(store, code)


def _check_basis_event(store: Store, model: Row, event_code: str | None) -> str | None:
    if not event_code:
        return None
    event = hydro_cal.get_event(store, event_code)
    if event["model_code"] != model["code"]:
        raise invalid("event_code", "event belongs to a different model")
    if event["kind"] != "calibration":
        raise invalid("event_code", "verification events cannot justify an adjustment")
    if event["status"] != "accepted":
        raise conflict(f"basis event {event['code']} is {event['status']}, not accepted")
    return str(event["code"])


def get_adjustment(store: Store, code: str) -> Row:
    row = queries.code_row(
        store, _ADJUSTMENT_SELECT + " WHERE a.code = ?", "hydro calibration adjustment", code
    )
    return _dress_adjustment(row)


def list_adjustments(
    store: Store,
    model_code: str | None = None,
    parameter: str | None = None,
    status: str | None = None,
) -> list[Row]:
    model = specs.optional_code(model_code, "model")
    wanted_parameter = specs.optional_choice(parameter, PARAMETERS, "parameter")
    wanted_status = specs.optional_choice(status, ADJUSTMENT_STATUSES, "status")
    rows = store.query_all(
        _ADJUSTMENT_SELECT
        + " WHERE (? IS NULL OR a.model_code = ?) AND (? IS NULL OR a.parameter = ?)"
        " AND (? IS NULL OR a.status = ?)"
        " ORDER BY a.effective_on, a.model_code, a.code",
        (model, model, wanted_parameter, wanted_parameter, wanted_status, wanted_status),
    )
    return [_dress_adjustment(row) for row in rows]


def set_adjustment_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Apply or reject a proposed adjustment.

    Applying a catchment-scope change writes the after value onto
    the model register, but only if the register still holds the
    recorded before value; otherwise the proposal is stale and
    applying it would silently undo a newer decision. Scoped
    (subcatchment/pipe-group) changes are recorded decisions that
    do not move the catchment-wide register values.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, ADJUSTMENT_STATUSES, "status")
    with store.transaction():
        adjustment = get_adjustment(store, code)
        current = str(adjustment["status"])
        specs.require_transition(
            "hydro calibration adjustment", ADJUSTMENT_TRANSITIONS, current, target
        )
        if target == "applied" and adjustment["scope"] == "catchment":
            model = hydro_cal.get_model(store, str(adjustment["model_code"]))
            column = _PARAMETER_RULES[str(adjustment["parameter"])][0]
            register_value = float(model[column])
            if abs(register_value - float(adjustment["before_value"])) > 1e-9:
                raise conflict(
                    f"adjustment {adjustment['code']} is stale: register holds"
                    f" {register_value:g}, proposal assumed {adjustment['before_value']:g}"
                )
            # Column comes from the closed parameter table above.
            store.execute(
                f"UPDATE hydro_cal_models SET {column} = ? WHERE code = ?",
                (adjustment["after_value"], model["code"]),
            )
        store.execute(
            "UPDATE hydro_cal_adjustments SET status = ? WHERE code = ?",
            (target, adjustment["code"]),
        )
        store.audit(
            actor, "status", "hydro_cal_adjustment", str(adjustment["code"]), f"{current}->{target}"
        )
    return get_adjustment(store, str(adjustment["code"]))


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
            event = hydro_cal.get_event(store, recal_completion_event_code)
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
