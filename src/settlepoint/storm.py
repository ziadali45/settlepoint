"""Storm events: named wet-weather episodes and their consequences.

A storm is recorded against the plant whose catchments it stressed.
Rainfall depth alone does not explain overflows, so the report joins
the storm window to overflow events in the plant's catchments and to
the daily flow readings the window overlaps: intensity, peak
utilisation and spill volume are the numbers a post-event review
actually argues about.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, invalid_transition
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_STORM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "forecast": ("active", "ended"),
    "active": ("ended",),
    "ended": ("reviewed",),
    "reviewed": (),
}

# Mean-intensity bands (mm/hour) used by meteorological services for
# rainfall characterisation; a storm is classified by its average rate
# over its recorded window, not by a single gauge burst.
_INTENSITY_BANDS = ((0.5, "drizzle"), (2.5, "light"), (10.0, "moderate"), (50.0, "heavy"))


def classify_intensity(mm_per_hour: float) -> str:
    """Rainfall character for a mean intensity; negative rates refuse."""
    rate = specs.require_non_negative(mm_per_hour, "mm_per_hour")
    for ceiling, label in _INTENSITY_BANDS:
        if rate < ceiling:
            return label
    return "violent"


def _decorate(row: dict[str, Any]) -> dict[str, Any]:
    """Add duration/intensity derivations to one storm row in place."""
    if row["ended_at"]:
        started = specs.parse_datetime(str(row["started_at"]), "started_at")
        ended = specs.parse_datetime(str(row["ended_at"]), "ended_at")
        hours = (ended - started).total_seconds() / 3600.0
        row["duration_hours"] = round(hours, 3)
        intensity = float(row["rainfall_mm"]) / hours if hours > 0 else 0.0
        row["mean_intensity_mm_h"] = round(intensity, 3)
        row["intensity_class"] = classify_intensity(intensity)
    else:
        row["duration_hours"] = None
        row["mean_intensity_mm_h"] = None
        row["intensity_class"] = None
    return row


def create_storm(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    started_at: str,
    *,
    ended_at: str | None = None,
    rainfall_mm: float = 0.0,
    peak_flow_m3d: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    started = specs.parse_datetime(started_at, "started_at")
    ended = specs.parse_datetime(ended_at, "ended_at") if ended_at else None
    if ended is not None and ended <= started:
        raise invalid("ended_at", "must be after started_at")
    rainfall = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    peak = (
        specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
        if peak_flow_m3d is not None
        else None
    )
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("storm_events", code):
            raise duplicate("storm event", code)
        store.execute(
            "INSERT INTO storm_events (code, plant_code, name, started_at, ended_at,"
            " rainfall_mm, peak_flow_m3d, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                name,
                specs.format_datetime(started),
                specs.format_datetime(ended) if ended else None,
                rainfall,
                peak,
                "ended" if ended else "forecast",
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "storm_event", code, f"plant={plant['code']} {name}")
    return get_storm(store, code)


def get_storm(store: Store, code: str) -> dict[str, Any]:
    return _decorate(store.fetch_code("storm_events", "storm event", code))


def list_storms(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, specs.STORM_STATUSES
    )
    rows = store.list_rows("storm_events", "started_at DESC, code DESC", filters)
    return [_decorate(row) for row in rows]


def transition_storm(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    ended_at: str | None = None,
    rainfall_mm: float | None = None,
    peak_flow_m3d: float | None = None,
) -> dict[str, Any]:
    """Move a storm through its lifecycle, recording observed totals.

    Ending a storm requires its end time (given now or already stored):
    an ended storm with no window cannot be joined to overflows.
    """
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.STORM_STATUSES, "status")
    rainfall = (
        specs.require_non_negative(rainfall_mm, "rainfall_mm") if rainfall_mm is not None else None
    )
    peak = (
        specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
        if peak_flow_m3d is not None
        else None
    )
    with store.transaction():
        storm = get_storm(store, code)
        current = str(storm["status"])
        if status not in _STORM_TRANSITIONS[current]:
            raise invalid_transition("storm event", current, status)
        ended = storm["ended_at"]
        if ended_at is not None:
            ended_dt = specs.parse_datetime(ended_at, "ended_at")
            started_dt = specs.parse_datetime(str(storm["started_at"]), "started_at")
            if ended_dt <= started_dt:
                raise invalid("ended_at", "must be after started_at")
            ended = specs.format_datetime(ended_dt)
        if status in ("ended", "reviewed") and not ended:
            raise invalid("ended_at", "ending a storm requires its end time")
        store.execute(
            "UPDATE storm_events SET status = ?, ended_at = ?,"
            " rainfall_mm = COALESCE(?, rainfall_mm),"
            " peak_flow_m3d = COALESCE(?, peak_flow_m3d) WHERE code = ?",
            (status, ended, rainfall, peak, storm["code"]),
        )
        store.audit(actor, "status", "storm_event", str(storm["code"]), f"{current}->{status}")
    return get_storm(store, code)
