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


def storm_report(store: Store, code: str) -> dict[str, Any]:
    """Join one storm window to spills and plant flow over the same hours.

    Overflows count only when they started inside the window and belong
    to a catchment draining to the storm's plant; flow readings are
    daily, so every reading day the window touches is included and the
    overlap is reported rather than pretending to hourly precision.
    """
    storm = get_storm(store, code)
    plant = get_plant(store, str(storm["plant_code"]))
    window_end = storm["ended_at"] or specs.format_datetime(specs.now_utc())
    spills = store.query_one_required(
        "SELECT COUNT(*) AS events,"
        " COALESCE(SUM(o.estimated_volume_m3), 0) AS volume_m3,"
        " SUM(CASE WHEN o.status != 'closed' THEN 1 ELSE 0 END) AS still_open,"
        " COUNT(DISTINCT o.catchment_code) AS catchments_hit"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE c.plant_code = ? AND o.started_at >= ? AND o.started_at <= ?",
        (plant["code"], storm["started_at"], window_end),
    )
    by_catchment = store.query_all(
        "SELECT o.catchment_code, COUNT(*) AS events,"
        " COALESCE(SUM(o.estimated_volume_m3), 0) AS volume_m3"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE c.plant_code = ? AND o.started_at >= ? AND o.started_at <= ?"
        " GROUP BY o.catchment_code ORDER BY volume_m3 DESC, o.catchment_code",
        (plant["code"], storm["started_at"], window_end),
    )
    first_day = str(storm["started_at"])[:10]
    last_day = str(window_end)[:10]
    flow = store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS total_flow_m3,"
        " COALESCE(MAX(flow_m3), 0) AS peak_day_flow_m3,"
        " COALESCE(SUM(rainfall_mm), 0) AS gauge_rainfall_mm"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["code"], first_day, last_day),
    )
    design = float(plant["design_flow_m3d"])
    peak_recorded = storm["peak_flow_m3d"]
    peak_for_utilisation = (
        float(peak_recorded) if peak_recorded is not None else float(flow["peak_day_flow_m3"])
    )
    return {
        "storm": storm,
        "plant_code": plant["code"],
        "window": {"started_at": storm["started_at"], "ended_at": storm["ended_at"]},
        "overflow_events": int(spills["events"]),
        "overflow_volume_m3": round(float(spills["volume_m3"]), 3),
        "overflows_still_open": int(spills["still_open"] or 0),
        "catchments_hit": int(spills["catchments_hit"]),
        "overflows_by_catchment": by_catchment,
        "flow_days_recorded": int(flow["days"]),
        "total_flow_m3": round(float(flow["total_flow_m3"]), 3),
        "peak_day_flow_m3": float(flow["peak_day_flow_m3"]),
        "gauge_rainfall_mm": round(float(flow["gauge_rainfall_mm"]), 3),
        "rainfall_discrepancy_mm": round(
            float(storm["rainfall_mm"]) - float(flow["gauge_rainfall_mm"]), 3
        ),
        "peak_utilisation_pct": round(100.0 * peak_for_utilisation / design, 2),
        "exceeded_design_flow": peak_for_utilisation > design,
        "spill_free": int(spills["events"]) == 0,
    }


def storm_season_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Season totals plus how much spilling happened inside storm windows."""
    plant = get_plant(store, plant_code)
    since_iso, until_iso = specs.require_date_range(since, until)
    totals = store.query_one_required(
        "SELECT COUNT(*) AS storms, COALESCE(SUM(rainfall_mm), 0) AS rainfall_mm,"
        " COALESCE(MAX(rainfall_mm), 0) AS wettest_mm,"
        " COALESCE(MAX(peak_flow_m3d), 0) AS highest_peak_m3d,"
        " SUM(CASE WHEN status IN ('forecast', 'active') THEN 1 ELSE 0 END) AS unfinished"
        " FROM storm_events WHERE plant_code = ?"
        " AND date(started_at) BETWEEN ? AND ?",
        (plant["code"], since_iso, until_iso),
    )
    spill_split = store.query_one_required(
        "SELECT COUNT(*) AS events,"
        " COALESCE(SUM(o.estimated_volume_m3), 0) AS volume_m3,"
        " SUM(CASE WHEN EXISTS (SELECT 1 FROM storm_events s"
        "   WHERE s.plant_code = ? AND o.started_at >= s.started_at"
        "     AND (s.ended_at IS NULL OR o.started_at <= s.ended_at))"
        "  THEN 1 ELSE 0 END) AS during_storms,"
        " COALESCE(SUM(CASE WHEN EXISTS (SELECT 1 FROM storm_events s"
        "   WHERE s.plant_code = ? AND o.started_at >= s.started_at"
        "     AND (s.ended_at IS NULL OR o.started_at <= s.ended_at))"
        "  THEN o.estimated_volume_m3 END), 0) AS volume_during_storms_m3"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE c.plant_code = ? AND date(o.started_at) BETWEEN ? AND ?",
        (plant["code"], plant["code"], plant["code"], since_iso, until_iso),
    )
    events = int(spill_split["events"])
    during = int(spill_split["during_storms"] or 0)
    return {
        "plant_code": plant["code"],
        "since": since_iso,
        "until": until_iso,
        "storms": int(totals["storms"]),
        "total_rainfall_mm": round(float(totals["rainfall_mm"]), 3),
        "wettest_storm_mm": float(totals["wettest_mm"]),
        "highest_peak_flow_m3d": float(totals["highest_peak_m3d"]),
        "unfinished_storms": int(totals["unfinished"] or 0),
        "overflow_events": events,
        "overflow_volume_m3": round(float(spill_split["volume_m3"]), 3),
        "overflows_during_storms": during,
        "overflows_outside_storms": events - during,
        "volume_during_storms_m3": round(float(spill_split["volume_during_storms_m3"]), 3),
        "dry_weather_spill_share_pct": round(100.0 * (events - during) / events, 2)
        if events
        else 0.0,
    }
