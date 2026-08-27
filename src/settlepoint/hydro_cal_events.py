"""Calibration and verification events for hydraulic models.

An event confronts one model build (registered in ``hydro_cal``)
with monitored evidence at one monitor; the point series lives in
``hydro_cal_points``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import queries, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.hydro_cal import get_model
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
EVENT_KINDS = ("calibration", "verification")
MONITOR_KINDS = ("flow", "depth", "flow_depth")
EVENT_STATUSES = ("recorded", "accepted", "voided")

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
    rainfall = specs.require_non_negative(event_rainfall_mm, "rainfall_mm")
    if rainfall > 1000.0:
        raise invalid("rainfall_mm", "must be at most 1000")
    values: dict[str, Any] = {
        "kind": specs.require_choice(event_kind, EVENT_KINDS, "kind"),
        "monitor_code": specs.require_code(event_monitor_code, "monitor_code"),
        "monitor_kind": specs.require_choice(event_monitor_kind, MONITOR_KINDS, "monitor_kind"),
        "started_on": started.isoformat(),
        "ended_on": ended.isoformat(),
        "rainfall_mm": rainfall,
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
