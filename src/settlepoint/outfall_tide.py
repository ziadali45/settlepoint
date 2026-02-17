"""Tide-window discharge scheduling records for an outfall.

Where discharge is timed to the tide, each window states when
it opens and closes, the tide state and height it is timed
for, and the volume planned through it. Windows for one
outfall must not overlap while planned or active -- the same
effluent cannot be scheduled twice -- and completing a window
records the volume actually discharged, so planned-versus-
actual utilisation is measured, never assumed. A window that
passed unused is marked missed, not deleted.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, outfall, outfall_plume, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
WINDOW_STATUSES = ("planned", "active", "complete", "missed", "cancelled")
WINDOW_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "complete", "missed", "cancelled"),
    "active": ("complete", "missed", "cancelled"),
    "complete": (),
    "missed": (),
    "cancelled": (),
}
WINDOW_REGISTRY = entities.Registry(
    "tide_discharge_windows", "tide discharge window", "tide_discharge_window"
)

_SELECT = (
    "SELECT w.*, o.plant_code FROM tide_discharge_windows w"
    " JOIN outfalls o ON o.code = w.outfall_code"
)


def _dress(window: Row) -> Row:
    opens = specs.parse_datetime(str(window["opens_at"]), "opens_at")
    closes = specs.parse_datetime(str(window["closes_at"]), "closes_at")
    hours = (closes - opens).total_seconds() / 3600.0
    planned = float(window["planned_volume_m3"])
    actual = window["actual_volume_m3"]
    return {
        **window,
        "duration_hours": round(hours, 4),
        "planned_rate_m3_h": round(planned / hours, 4) if hours else None,
        "actual_rate_m3_h": (
            round(float(actual) / hours, 4) if actual is not None and hours else None
        ),
        "utilisation_pct": (
            round(100.0 * float(actual) / planned, 2)
            if actual is not None and planned > 0
            else None
        ),
        "volume_variance_m3": (round(float(actual) - planned, 4) if actual is not None else None),
    }


def get_window(store: Store, code: str) -> Row:
    window = queries.code_row(store, _SELECT + " WHERE w.code = ?", "tide discharge window", code)
    return _dress(window)


def create_window(
    store: Store,
    actor: str | None,
    code: str,
    outfall_code: str,
    window_opens_at: str,
    window_closes_at: str,
    window_tide_state: str,
    window_planned_volume_m3: float,
    *,
    window_tide_height_m: float = 0.0,
) -> Row:
    """Schedule one tide-window discharge, refusing overlaps."""
    opens = specs.parse_datetime(window_opens_at, "opens_at")
    closes = specs.parse_datetime(window_closes_at, "closes_at")
    if closes <= opens:
        raise invalid("closes_at", "must be after opens_at")
    if (closes - opens).total_seconds() > 48 * 3600:
        raise invalid("closes_at", "a tide window must not exceed 48 hours")
    height = specs.require_finite(window_tide_height_m, "tide_height_m")
    if not -15.0 <= height <= 20.0:
        raise invalid("tide_height_m", "must be between -15 and 20")
    values = {
        "opens_at": specs.format_datetime(opens),
        "closes_at": specs.format_datetime(closes),
        "tide_state": specs.require_choice(
            window_tide_state, outfall_plume.TIDE_STATES, "tide_state"
        ),
        "tide_height_m": height,
        "planned_volume_m3": specs.require_non_negative(
            window_planned_volume_m3, "planned_volume_m3"
        ),
        "actual_volume_m3": None,
        "status": "planned",
    }

    def _free(parent: Row) -> None:
        if parent["status"] == "decommissioned":
            raise conflict(f"outfall {parent['code']} is decommissioned")
        clash = store.query_one(
            "SELECT code FROM tide_discharge_windows WHERE outfall_code = ?"
            " AND status IN ('planned', 'active')"
            " AND opens_at < ? AND closes_at > ? ORDER BY opens_at LIMIT 1",
            (parent["code"], values["closes_at"], values["opens_at"]),
        )
        if clash is not None:
            raise conflict(f"tide window overlaps {clash['code']} on outfall {parent['code']}")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        WINDOW_REGISTRY,
        specs.require_code(code),
        outfall.get_outfall,
        outfall_code,
        "outfall_code",
        values,
        get_window,
        audit_prefix="outfall",
        check=_free,
    )


def list_windows(
    store: Store,
    outfall_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    outfall_filter = specs.optional_code(outfall_code, "outfall")
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, WINDOW_STATUSES, "status")
    rows = store.query_all(
        _SELECT + " WHERE (? IS NULL OR w.outfall_code = ?) AND (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR w.status = ?) ORDER BY w.opens_at, w.code",
        (outfall_filter, outfall_filter, plant, plant, wanted, wanted),
    )
    return [_dress(row) for row in rows]


def set_window_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    window_actual_volume_m3: float | None = None,
) -> Row:
    """Move a window; completing demands the actual volume."""
    actor = require_actor(actor)
    target = specs.require_choice(status, WINDOW_STATUSES, "status")
    with store.transaction():
        window = get_window(store, code)
        specs.require_transition(
            "tide discharge window", WINDOW_TRANSITIONS, str(window["status"]), target
        )
        if target == "complete":
            if window_actual_volume_m3 is None:
                raise invalid(
                    "actual_volume_m3", "completing a tide window requires the actual volume"
                )
            actual = specs.require_non_negative(window_actual_volume_m3, "actual_volume_m3")
            store.execute(
                "UPDATE tide_discharge_windows SET status = ?, actual_volume_m3 = ? WHERE code = ?",
                (target, actual, window["code"]),
            )
        else:
            if window_actual_volume_m3 is not None:
                raise invalid(
                    "actual_volume_m3", "only a completed window records an actual volume"
                )
            store.execute(
                "UPDATE tide_discharge_windows SET status = ? WHERE code = ?",
                (target, window["code"]),
            )
        store.audit(actor, "status", "tide_discharge_window", str(window["code"]), target)
    return get_window(store, str(window["code"]))
