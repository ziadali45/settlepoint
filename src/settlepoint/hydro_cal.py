"""Network hydraulic model calibration: register, events, points.

This is the whole-model counterpart to the per-pipe observations in
``calibration``: a versioned hydraulic model of one catchment is
confronted with monitored storm/dry-weather events, each event
carrying the observed-versus-modelled flow (and optionally depth)
series at one monitor. Calibration events are the evidence used to
adjust parameters; verification events are held back from tuning
and only judged, so a model cannot grade its own homework. The
metrics and confidence grading live in ``hydro_cal_metrics``,
parameter adjustments and recalibration tasks in
``hydro_cal_adjustments``, reporting in ``hydro_cal_reports`` and
the event point series in ``hydro_cal_points``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import queries, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.hydro_cal_events import EVENT_KINDS as EVENT_KINDS
from settlepoint.hydro_cal_events import EVENT_STATUSES as EVENT_STATUSES
from settlepoint.hydro_cal_events import MONITOR_KINDS as MONITOR_KINDS
from settlepoint.hydro_cal_events import create_event as create_event
from settlepoint.hydro_cal_events import get_event as get_event
from settlepoint.hydro_cal_events import list_events as list_events
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ROUGHNESS_BASES = ("material_table", "field_survey", "calibrated", "assumed", "vendor_default")
MODEL_STATUSES = ("draft", "active", "superseded", "retired")
MODEL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "retired"),
    "active": ("superseded", "retired"),
    "superseded": ("active", "retired"),
    "retired": (),
}
# Stated physical bounds: Manning n for sewers in service sits well
# inside this band, and a runoff coefficient is a fraction by
# definition. Values outside are entry errors, refused not clamped.
ROUGHNESS_N_MAX = 0.1
INFILTRATION_MAX_MM_DAY = 100.0

_MODEL_SELECT = (
    "SELECT m.*, c.plant_code, c.name AS catchment_name,"
    " (SELECT COUNT(*) FROM hydro_cal_events e WHERE e.model_code = m.code"
    "  AND e.status <> 'voided') AS events,"
    " (SELECT COUNT(*) FROM hydro_cal_events e WHERE e.model_code = m.code"
    "  AND e.kind = 'calibration' AND e.status = 'accepted')"
    "  AS accepted_calibrations,"
    " (SELECT COUNT(*) FROM hydro_cal_events e WHERE e.model_code = m.code"
    "  AND e.kind = 'verification' AND e.status = 'accepted')"
    "  AS accepted_verifications"
    " FROM hydro_cal_models m JOIN catchments c ON c.code = m.catchment_code"
)


def create_model(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    model_name: str,
    model_version_label: str,
    model_software: str,
    model_roughness_basis: str,
    model_base_roughness_n: float,
    model_infiltration_mm_day: float,
    model_runoff_coefficient: float,
    model_built_on: str,
    *,
    model_recal_interval_days: int = 730,
) -> Row:
    """Register one model build for a catchment, as a draft.

    A catchment may hold many builds but only one active model;
    activation is a separate, audited step (``set_model_status``)
    so registering a candidate never silently replaces the model
    decisions are currently based on.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    values: dict[str, Any] = {
        "name": specs.require_text(model_name, "name"),
        "version_label": specs.require_text(model_version_label, "version_label", max_length=64),
        "software": specs.require_text(model_software, "software", max_length=128),
        "roughness_basis": specs.require_choice(
            model_roughness_basis, ROUGHNESS_BASES, "roughness_basis"
        ),
        "base_roughness_n": specs.require_positive_at_most(
            model_base_roughness_n, "base_roughness_n", ROUGHNESS_N_MAX
        ),
        "infiltration_mm_day": _bounded(
            model_infiltration_mm_day, "infiltration_mm_day", INFILTRATION_MAX_MM_DAY
        ),
        "runoff_coefficient": specs.require_positive_at_most(
            model_runoff_coefficient, "runoff_coefficient", 1.0
        ),
        "recal_interval_days": specs.require_whole(
            model_recal_interval_days, "recal_interval_days", 30, 3650
        ),
        "built_on": specs.parse_date(model_built_on, "built_on").isoformat(),
        "status": "draft",
    }
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        if store.exists("hydro_cal_models", code):
            raise duplicate("hydraulic model", code)
        clash = store.query_one(
            "SELECT code FROM hydro_cal_models WHERE catchment_code = ? AND version_label = ?",
            (catchment["code"], values["version_label"]),
        )
        if clash is not None:
            raise duplicate(
                "hydraulic model version", f"{catchment['code']}/{values['version_label']}"
            )
        store.insert_row(
            "hydro_cal_models",
            {
                "code": code,
                "catchment_code": catchment["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "hydro_cal_model", code, f"catchment={catchment['code']}")
    return get_model(store, code)


def _bounded(value: float, field: str, maximum: float) -> float:
    checked = specs.require_non_negative(value, field)
    if checked > maximum:
        raise invalid(field, f"must be at most {maximum:g}")
    return checked


def get_model(store: Store, code: str) -> Row:
    return queries.code_row(store, _MODEL_SELECT + " WHERE m.code = ?", "hydraulic model", code)


def list_models(
    store: Store,
    catchment_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, MODEL_STATUSES, "status")
    return store.query_all(
        _MODEL_SELECT + " WHERE (? IS NULL OR m.catchment_code = ?)"
        " AND (? IS NULL OR c.plant_code = ?) AND (? IS NULL OR m.status = ?)"
        " ORDER BY c.plant_code, m.catchment_code, m.built_on, m.code",
        (catchment, catchment, plant, plant, wanted, wanted),
    )


def set_model_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a model through its lifecycle.

    Activating a model supersedes the catchment's currently active
    model in the same transaction: exactly one build is the basis
    for decisions at any time, and the handover is audited on both
    rows rather than leaving two actives to argue about.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, MODEL_STATUSES, "status")
    with store.transaction():
        model = get_model(store, code)
        current = str(model["status"])
        specs.require_transition("hydraulic model", MODEL_TRANSITIONS, current, target)
        if target == "active":
            incumbent = store.query_one(
                "SELECT code FROM hydro_cal_models"
                " WHERE catchment_code = ? AND status = 'active' AND code <> ?",
                (model["catchment_code"], model["code"]),
            )
            if incumbent is not None:
                store.execute(
                    "UPDATE hydro_cal_models SET status = 'superseded' WHERE code = ?",
                    (incumbent["code"],),
                )
                store.audit(
                    actor,
                    "status",
                    "hydro_cal_model",
                    str(incumbent["code"]),
                    f"active->superseded by {model['code']}",
                )
        store.execute(
            "UPDATE hydro_cal_models SET status = ? WHERE code = ?", (target, model["code"])
        )
        store.audit(actor, "status", "hydro_cal_model", str(model["code"]), f"{current}->{target}")
    return get_model(store, str(model["code"]))


def active_model(store: Store, catchment_code: str) -> Row | None:
    """The catchment's active model, or None when none is activated."""
    catchment = get_catchment(store, catchment_code)
    return store.query_one(
        _MODEL_SELECT + " WHERE m.catchment_code = ? AND m.status = 'active'", (catchment["code"],)
    )
