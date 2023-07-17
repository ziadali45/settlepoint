"""Overflow spill compliance: frequency, duration, dry-weather spills.

Event-duration monitoring judges storm overflows on how often they
spill, for how long, and whether spills happen in dry weather (the
clearest sign of a capacity or blockage problem). This report
aggregates overflow events per catchment over a period: spill count,
total and longest duration, estimated volume, dry-weather share
(cause recorded as dry weather or no rainfall), and a traffic-light
assessment against configurable count/duration thresholds. Open
spills are measured to the as-of moment and flagged, never treated
as zero duration.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store

DEFAULT_MAX_SPILLS = 10
DEFAULT_MAX_DURATION_HOURS = 100.0
# Causes that indicate a spill without storm rainfall: the clearest
# sign of blockage, failure or chronic under-capacity.
DRY_WEATHER_CAUSES = ("blockage", "pump_failure", "power_failure", "structural_failure")


def _duration_hours(row: dict[str, Any], as_of: Any) -> float:
    started = specs.parse_datetime(str(row["started_at"]), "started_at")
    ended = specs.parse_datetime(str(row["ended_at"]), "ended_at") if row["ended_at"] else as_of
    return max(0.0, (ended - started).total_seconds() / 3600.0)


def spill_report(
    store: Store,
    catchment_code: str,
    since: str | None = None,
    until: str | None = None,
    *,
    max_spills: int = DEFAULT_MAX_SPILLS,
    max_duration_hours: float = DEFAULT_MAX_DURATION_HOURS,
    as_of: str | None = None,
) -> dict[str, Any]:
    catchment = get_catchment(store, catchment_code)
    if max_spills < 0:
        raise invalid("max_spills", "must not be negative")
    duration_limit = specs.require_non_negative(max_duration_hours, "max_duration_hours")
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    rows = store.query_all(
        "SELECT * FROM overflow_events WHERE catchment_code = ?"
        " AND (? IS NULL OR date(started_at) >= ?)"
        " AND (? IS NULL OR date(started_at) <= ?)"
        " ORDER BY started_at, code",
        (catchment["code"], *specs.optional_date_range(since, until)),
    )
    spills = []
    for row in rows:
        hours = _duration_hours(row, moment)
        spills.append(
            {
                "code": row["code"],
                "started_at": row["started_at"],
                "ended_at": row["ended_at"],
                "duration_hours": round(hours, 3),
                "estimated_volume_m3": row["estimated_volume_m3"],
                "cause": row["cause"],
                "status": row["status"],
                "dry_weather": str(row["cause"]) in DRY_WEATHER_CAUSES,
            }
        )
    total_hours = sum(float(spill["duration_hours"]) for spill in spills)
    dry = [spill for spill in spills if spill["dry_weather"]]
    count_breach = len(spills) > max_spills
    duration_breach = total_hours > duration_limit
    if dry or (count_breach and duration_breach):
        assessment = "red"
    elif count_breach or duration_breach:
        assessment = "amber"
    else:
        assessment = "green"
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "since": since,
        "until": until,
        "spills": len(spills),
        "open_spills": sum(1 for spill in spills if spill["status"] == "open"),
        "total_duration_hours": round(total_hours, 3),
        "longest_duration_hours": round(
            max((float(s["duration_hours"]) for s in spills), default=0.0), 3
        ),
        "mean_duration_hours": round(total_hours / len(spills), 3) if spills else None,
        "total_volume_m3": round(sum(float(s["estimated_volume_m3"]) for s in spills), 3),
        "dry_weather_spills": len(dry),
        "dry_weather_share_pct": round(100.0 * len(dry) / len(spills), 2) if spills else None,
        "max_spills": max_spills,
        "max_duration_hours": duration_limit,
        "count_breach": count_breach,
        "duration_breach": duration_breach,
        "assessment": assessment,
        "events": spills,
    }


def network_spill_summary(
    store: Store, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Spill assessment for every catchment, worst first."""
    catchments = store.query_all("SELECT code FROM catchments ORDER BY code")
    reports = [spill_report(store, str(row["code"]), since, until) for row in catchments]
    rank = {"red": 0, "amber": 1, "green": 2}
    reports.sort(key=lambda report: (rank[str(report["assessment"])], -report["spills"]))
    return {
        "catchments": len(reports),
        "red": sum(1 for report in reports if report["assessment"] == "red"),
        "amber": sum(1 for report in reports if report["assessment"] == "amber"),
        "green": sum(1 for report in reports if report["assessment"] == "green"),
        "total_spills": sum(int(report["spills"]) for report in reports),
        "dry_weather_spills": sum(int(report["dry_weather_spills"]) for report in reports),
        "reports": [
            {key: value for key, value in report.items() if key != "events"} for report in reports
        ],
    }
