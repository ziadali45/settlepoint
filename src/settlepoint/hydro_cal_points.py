"""Event point series for hydraulic model calibration.

Points are the observed-versus-modelled evidence attached to one
calibration or verification event in ``hydro_cal_events``; accepting or
voiding the event freezes or retires that evidence.
"""

from __future__ import annotations

from typing import Any

from settlepoint import hydro_cal_events, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
POINT_QUALITIES = ("good", "suspect", "bad")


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
        event = hydro_cal_events.get_event(store, event_code)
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
    event = hydro_cal_events.get_event(store, event_code)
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
        event = hydro_cal_events.get_event(store, code)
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
    return hydro_cal_events.get_event(store, str(event["code"]))


def void_event(store: Store, actor: str | None, code: str, event_void_reason: str) -> Row:
    """Void an event with a stated reason; the series is kept."""
    actor = require_actor(actor)
    reason = specs.require_text(event_void_reason, "void_reason")
    with store.transaction():
        event = hydro_cal_events.get_event(store, code)
        if event["status"] == "voided":
            raise conflict(f"hydro calibration event {event['code']} is already voided")
        store.execute(
            "UPDATE hydro_cal_events SET status = 'voided', void_reason = ? WHERE code = ?",
            (reason, event["code"]),
        )
        store.audit(actor, "void", "hydro_cal_event", str(event["code"]), reason)
    return hydro_cal_events.get_event(store, str(event["code"]))
