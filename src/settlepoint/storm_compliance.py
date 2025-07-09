"""Storm overflow compliance returns: targets, periods, snapshots.

``spill_compliance`` answers a live question over overflow events;
this module owns the return that is actually submitted. A target
states, per catchment and effective period, the spill count,
duration and dry-weather spill count a return is judged against.
Freezing a return period snapshots every catchment of the plant
exactly as measured then, so later event edits cannot move a
prepared or submitted return. Monitor days carry the rainfall and
event-duration uptime behind each snapshot: a completeness score
below the stated floor makes the snapshot partial, never silently
complete. Checklist, sign-off and dry-spill investigations live in
``storm_compliance_workflow``; cross-catchment reporting in
``storm_compliance_reports``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import entities, ranking, specs, spill_compliance
from settlepoint.network import get_catchment
from settlepoint.store import Store

Row = dict[str, Any]
PERIOD_KINDS = ("monthly", "annual")
PERIOD_STATUSES = ("draft", "prepared", "signed_off", "submitted", "superseded")
CLASSIFICATIONS = ("compliant", "at_risk", "breach", "unclassified")
GAUGE_STATUSES = ("ok", "degraded", "offline")
# A return whose monitors covered less than this share of the period
# is reported partial: the missing days could hide spills.
COMPLETENESS_FLOOR_PCT = 90.0
# Within this share of a target ceiling a catchment is at risk even
# though it has not breached yet.
AT_RISK_SHARE = 0.8
TARGET_REGISTRY = entities.Registry("storm_targets", "storm target", "storm_target")
PERIOD_REGISTRY = entities.Registry(
    "storm_return_periods", "storm return period", "storm_return_period"
)


def classify(spills: int, duration_hours: float, dry_spills: int, target: Row | None) -> str:
    """Judge measured spills against one target row, or none.

    Breach is any measure over its ceiling; at risk is any measure
    at or beyond the stated share of a positive ceiling, so a
    catchment exactly on its ceiling is at risk, not compliant.
    Without a target in force the honest answer is unclassified.
    """
    if target is None:
        return "unclassified"
    measured = (
        (float(spills), float(target["max_spills"])),
        (float(duration_hours), float(target["max_duration_hours"])),
        (float(dry_spills), float(target["max_dry_spills"])),
    )
    if any(value > ceiling for value, ceiling in measured):
        return "breach"
    if any(ceiling > 0 and value >= AT_RISK_SHARE * ceiling for value, ceiling in measured):
        return "at_risk"
    return "compliant"


def catchment_stats(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Measured spills, rainfall and coverage for one catchment window.

    Durations sum closed events only; an event with no end time is
    counted as missing duration and flags the window partial rather
    than contributing a guessed duration. Completeness is the
    uptime-weighted monitor days over the calendar days expected.
    """
    catchment = get_catchment(store, catchment_code)
    start, end = specs.require_date_range(since, until)
    expected = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    dry_causes = spill_compliance.DRY_WEATHER_CAUSES
    spills = store.query_one_required(
        "SELECT COUNT(*) AS spills,"
        " SUM(CASE WHEN cause IN (?, ?, ?, ?) THEN 1 ELSE 0 END) AS dry_spills,"
        " SUM(CASE WHEN status <> 'closed' THEN 1 ELSE 0 END) AS open_spills,"
        " SUM(CASE WHEN ended_at IS NULL THEN 1 ELSE 0 END) AS missing_duration,"
        " COALESCE(SUM(CASE WHEN ended_at IS NOT NULL THEN"
        "   (julianday(ended_at) - julianday(started_at)) * 24.0 END), 0)"
        "   AS duration_hours,"
        " COALESCE(MAX(CASE WHEN ended_at IS NOT NULL THEN"
        "   (julianday(ended_at) - julianday(started_at)) * 24.0 END), 0)"
        "   AS longest_hours,"
        " COALESCE(SUM(estimated_volume_m3), 0) AS volume_m3"
        " FROM overflow_events WHERE catchment_code = ?"
        " AND date(started_at) BETWEEN ? AND ?",
        (*dry_causes, catchment["code"], start, end),
    )
    monitor = store.query_one_required(
        "SELECT COUNT(*) AS monitor_days,"
        " COALESCE(SUM(rainfall_mm), 0) AS rainfall_mm,"
        " COALESCE(SUM(monitor_uptime_pct), 0) AS uptime_sum,"
        " SUM(CASE WHEN gauge_status <> 'ok' THEN 1 ELSE 0 END) AS degraded_days"
        " FROM storm_monitor_days WHERE catchment_code = ?"
        " AND read_on BETWEEN ? AND ?",
        (catchment["code"], start, end),
    )
    rainfall = round(float(monitor["rainfall_mm"]), 3)
    completeness = min(100.0, float(monitor["uptime_sum"]) / expected)
    count = int(spills["spills"])
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "since": start,
        "until": end,
        "expected_days": expected,
        "spills": count,
        "dry_spills": int(spills["dry_spills"] or 0),
        "open_spills": int(spills["open_spills"] or 0),
        "missing_duration": int(spills["missing_duration"] or 0),
        "total_duration_hours": round(float(spills["duration_hours"]), 3),
        "longest_duration_hours": round(float(spills["longest_hours"]), 3),
        "volume_m3": round(float(spills["volume_m3"]), 3),
        "rainfall_mm": rainfall,
        "monitor_days": int(monitor["monitor_days"]),
        "degraded_days": int(monitor["degraded_days"] or 0),
        "completeness_pct": round(completeness, 2),
        "spills_per_100mm": round(100.0 * count / rainfall, 4) if rainfall > 0 else None,
        "duration_per_100mm": (
            round(100.0 * float(spills["duration_hours"]) / rainfall, 4) if rainfall > 0 else None
        ),
        "dry_share_pct": ranking.pct(int(spills["dry_spills"] or 0), count),
        "partial": (
            int(spills["missing_duration"] or 0) > 0 or completeness < COMPLETENESS_FLOOR_PCT
        ),
    }
