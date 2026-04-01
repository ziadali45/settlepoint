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
``hydro_cal_adjustments``, reporting in ``hydro_cal_reports``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import queries, specs
from settlepoint.errors import conflict, duplicate, invalid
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
EVENT_KINDS = ("calibration", "verification")
MONITOR_KINDS = ("flow", "depth", "flow_depth")
EVENT_STATUSES = ("recorded", "accepted", "voided")
POINT_QUALITIES = ("good", "suspect", "bad")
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


_EVENT_SELECT = (
    "SELECT e.*, m.catchment_code, m.version_label, c.plant_code,"
    " (SELECT COUNT(*) FROM hydro_cal_points p WHERE p.event_code = e.code) AS points,"
    " (SELECT COUNT(*) FROM hydro_cal_points p WHERE p.event_code = e.code"
    "  AND p.quality = 'good') AS good_points,"
    " (SELECT COUNT(*) FROM hydro_cal_points p WHERE p.event_code = e.code"
    "  AND p.observed_depth_m IS NOT NULL) AS depth_points"
    " FROM hydro_cal_events e"
    " JOIN hydro_cal_models m ON m.code = e.model_code"
    " JOIN catchments c ON c.code = m.catchment_code"
)


def create_event(
    store: Store,
    actor: str | None,
    code: str,
    model_code: str,
    event_kind: str,
    event_monitor_code: str,
    event_monitor_kind: str,
    event_started_on: str,
    event_ended_on: str,
    *,
    event_rainfall_mm: float = 0.0,
    event_antecedent_dry_days: int = 0,
) -> Row:
    """Record one calibration or verification event at one monitor.

    The kind is fixed at recording: an event used to tune the
    model can never be relabelled verification afterwards, which
    is what keeps the verification evidence honest. Retired
    models take no new events; superseded models may, because
    checking an old build against a new storm is legitimate.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    started = specs.parse_date(event_started_on, "started_on")
    ended = specs.parse_date(event_ended_on, "ended_on")
    if ended < started:
        raise invalid("ended_on", "must not precede started_on")
    values: dict[str, Any] = {
        "kind": specs.require_choice(event_kind, EVENT_KINDS, "kind"),
        "monitor_code": specs.require_code(event_monitor_code, "monitor_code"),
        "monitor_kind": specs.require_choice(event_monitor_kind, MONITOR_KINDS, "monitor_kind"),
        "started_on": started.isoformat(),
        "ended_on": ended.isoformat(),
        "rainfall_mm": _bounded(event_rainfall_mm, "rainfall_mm", 1000.0),
        "antecedent_dry_days": specs.require_whole(
            event_antecedent_dry_days, "antecedent_dry_days", 0, 365
        ),
        "status": "recorded",
        "void_reason": "",
    }
    with store.transaction():
        model = get_model(store, model_code)
        if model["status"] == "retired":
            raise conflict(f"hydraulic model {model['code']} is retired")
        if store.exists("hydro_cal_events", code):
            raise duplicate("hydro calibration event", code)
        store.insert_row(
            "hydro_cal_events",
            {
                "code": code,
                "model_code": model["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(
            actor, "create", "hydro_cal_event", code, f"model={model['code']} kind={values['kind']}"
        )
    return get_event(store, code)


def get_event(store: Store, code: str) -> Row:
    event = queries.code_row(
        store, _EVENT_SELECT + " WHERE e.code = ?", "hydro calibration event", code
    )
    return {**event, "duration_days": _duration_days(event)}


def _duration_days(event: Row) -> int:
    started = specs.parse_date(str(event["started_on"]), "started_on")
    ended = specs.parse_date(str(event["ended_on"]), "ended_on")
    return (ended - started).days + 1


def list_events(
    store: Store,
    model_code: str | None = None,
    catchment_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    model = specs.optional_code(model_code, "model")
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted_kind = specs.optional_choice(kind, EVENT_KINDS, "kind")
    wanted_status = specs.optional_choice(status, EVENT_STATUSES, "status")
    rows = store.query_all(
        _EVENT_SELECT
        + " WHERE (? IS NULL OR e.model_code = ?) AND (? IS NULL OR m.catchment_code = ?)"
        " AND (? IS NULL OR e.kind = ?) AND (? IS NULL OR e.status = ?)"
        " AND (? IS NULL OR e.started_on >= ?) AND (? IS NULL OR e.started_on <= ?)"
        " ORDER BY e.started_on, e.model_code, e.code",
        (
            model,
            model,
            catchment,
            catchment,
            wanted_kind,
            wanted_kind,
            wanted_status,
            wanted_status,
            *specs.optional_date_range(since, until),
        ),
    )
    return [{**row, "duration_days": _duration_days(row)} for row in rows]


def add_point(
    store: Store,
    actor: str | None,
    event_code: str,
    point_observed_at: str,
    point_observed_flow_l_s: float,
    point_modelled_flow_l_s: float,
    *,
    point_observed_depth_m: float | None = None,
    point_modelled_depth_m: float | None = None,
    point_quality: str = "good",
) -> Row:
    """Add one observed/modelled pair to an event series.

    Points may only be added while the event is still recorded:
    once accepted, the series is frozen evidence, so a metric
    quoted last month still recomputes to the same number today.
    Depth is a pair or absent, never half-recorded. Bad-quality
    points are kept and counted but excluded from metrics.
    """
    actor = require_actor(actor)
    observed_at = specs.format_datetime(specs.parse_datetime(point_observed_at, "observed_at"))
    if (point_observed_depth_m is None) != (point_modelled_depth_m is None):
        raise invalid("observed_depth_m", "depths must be recorded as a modelled/observed pair")
    depths = specs.optional_non_negative(
        {"observed_depth_m": point_observed_depth_m, "modelled_depth_m": point_modelled_depth_m}
    )
    values: dict[str, Any] = {
        "observed_at": observed_at,
        "observed_flow_l_s": specs.require_non_negative(
            point_observed_flow_l_s, "observed_flow_l_s"
        ),
        "modelled_flow_l_s": specs.require_non_negative(
            point_modelled_flow_l_s, "modelled_flow_l_s"
        ),
        **depths,
        "quality": specs.require_choice(point_quality, POINT_QUALITIES, "quality"),
    }
    with store.transaction():
        event = get_event(store, event_code)
        if event["status"] != "recorded":
            raise conflict(f"hydro calibration event {event['code']} is {event['status']}")
        day = observed_at[:10]
        if not str(event["started_on"]) <= day <= str(event["ended_on"]):
            raise invalid("observed_at", "must fall inside the event window")
        clash = store.query_one(
            "SELECT observed_at FROM hydro_cal_points WHERE event_code = ? AND observed_at = ?",
            (event["code"], observed_at),
        )
        if clash is not None:
            raise duplicate("hydro calibration point", f"{event['code']}/{observed_at}")
        store.insert_reading(
            "hydro_cal_points",
            {
                "event_code": event["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "point", "hydro_cal_event", str(event["code"]), observed_at)
    return {
        "event_code": event["code"],
        "model_code": event["model_code"],
        "catchment_code": event["catchment_code"],
        **values,
        "flow_error_l_s": round(values["modelled_flow_l_s"] - values["observed_flow_l_s"], 3),
    }


def list_points(store: Store, event_code: str) -> list[Row]:
    event = get_event(store, event_code)
    rows = store.query_all(
        "SELECT * FROM hydro_cal_points WHERE event_code = ? ORDER BY observed_at", (event["code"],)
    )
    return [
        {
            **row,
            "flow_error_l_s": round(
                float(row["modelled_flow_l_s"]) - float(row["observed_flow_l_s"]), 3
            ),
            "depth_error_m": (
                round(float(row["modelled_depth_m"]) - float(row["observed_depth_m"]), 3)
                if row["observed_depth_m"] is not None
                else None
            ),
        }
        for row in rows
    ]


def accept_event(store: Store, actor: str | None, code: str) -> Row:
    """Accept an event as evidence, freezing its point series.

    At least three good points are required: Nash-Sutcliffe over
    one or two points is arithmetic theatre, not calibration.
    """
    actor = require_actor(actor)
    with store.transaction():
        event = get_event(store, code)
        if event["status"] != "recorded":
            raise conflict(f"hydro calibration event {event['code']} is {event['status']}")
        if int(event["good_points"]) < 3:
            raise conflict(
                f"hydro calibration event {event['code']} has {event['good_points']}"
                " good points; 3 are required before acceptance"
            )
        store.execute(
            "UPDATE hydro_cal_events SET status = 'accepted' WHERE code = ?", (event["code"],)
        )
        store.audit(actor, "accept", "hydro_cal_event", str(event["code"]), str(event["kind"]))
    return get_event(store, str(event["code"]))


def void_event(store: Store, actor: str | None, code: str, event_void_reason: str) -> Row:
    """Void an event with a stated reason; the series is kept."""
    actor = require_actor(actor)
    reason = specs.require_text(event_void_reason, "void_reason")
    with store.transaction():
        event = get_event(store, code)
        if event["status"] == "voided":
            raise conflict(f"hydro calibration event {event['code']} is already voided")
        store.execute(
            "UPDATE hydro_cal_events SET status = 'voided', void_reason = ? WHERE code = ?",
            (reason, event["code"]),
        )
        store.audit(actor, "void", "hydro_cal_event", str(event["code"]), reason)
    return get_event(store, str(event["code"]))
