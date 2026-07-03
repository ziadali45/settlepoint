"""Storm compliance trends and comparisons across plants and years.

The single-window reports live in ``storm_compliance_reports``;
this module puts them side by side: monthly trend, plant ranking,
catchment ranking within a plant, and one calendar year against
the previous. Rainfall adjustment carries through every
comparison, so a wet period is never judged like a dry one.
"""

from __future__ import annotations

from typing import Any

from settlepoint import queries, ranking, specs, storm_compliance_reports
from settlepoint.store import Store

Row = dict[str, Any]


def trend(store: Store, plant_code: str) -> Row:
    """Monthly spills, dry spills, duration and mean catchment rainfall."""

    def dress(row: Row) -> Row:
        rainfall = round(float(row["rainfall_mm"]), 3)
        spills = int(row["spills"])
        return {
            "month": row["month"],
            "spills": spills,
            "dry_spills": int(row["dry_spills"] or 0),
            "duration_hours": round(float(row["duration_hours"]), 3),
            "volume_m3": round(float(row["volume_m3"]), 3),
            "mean_rainfall_mm": rainfall,
            "spills_per_100mm": round(100.0 * spills / rainfall, 4) if rainfall > 0 else None,
        }

    return queries.plant_monthly_trend(
        store,
        plant_code,
        "SELECT substr(o.started_at, 1, 7) AS month, COUNT(*) AS spills,"
        " SUM(CASE WHEN o.cause IN ('blockage', 'pump_failure',"
        "   'power_failure', 'structural_failure') THEN 1 ELSE 0 END) AS dry_spills,"
        " COALESCE(SUM(CASE WHEN o.ended_at IS NOT NULL THEN"
        "   (julianday(o.ended_at) - julianday(o.started_at)) * 24.0 END), 0)"
        "   AS duration_hours,"
        " COALESCE(SUM(o.estimated_volume_m3), 0) AS volume_m3,"
        " COALESCE((SELECT SUM(m.rainfall_mm) / COUNT(DISTINCT m.catchment_code)"
        "   FROM storm_monitor_days m JOIN catchments mc"
        "     ON mc.code = m.catchment_code"
        "   WHERE mc.plant_code = c.plant_code"
        "     AND substr(m.read_on, 1, 7) = substr(o.started_at, 1, 7)), 0)"
        "   AS rainfall_mm"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE c.plant_code = ? GROUP BY month ORDER BY month",
        dress,
        total=("total_spills", "spills"),
    )


def compare(store: Store, since: str, until: str) -> Row:
    """Rank plants by rainfall-adjusted spills; fewest is best."""
    return ranking.compare_plants(
        store,
        since,
        until,
        storm_compliance_reports.summary,
        "spills_per_100mm",
        "best_rainfall_adjusted",
        higher_is_better=False,
    )


def catchment_compare(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Rank one plant's catchments by rainfall-adjusted spills."""
    adjusted = storm_compliance_reports.rainfall_adjusted(store, plant_code, since, until)
    rows = sorted(
        adjusted["catchments"],
        key=lambda row: (
            row["spills_per_100mm"] is None,
            float(row["spills_per_100mm"] or 0.0),
            str(row["catchment_code"]),
        ),
    )
    return {
        "plant_code": adjusted["plant_code"],
        "since": adjusted["since"],
        "until": adjusted["until"],
        "catchments": rows,
        "best_catchment": rows[0]["catchment_code"] if rows else None,
        "worst_catchment": rows[-1]["catchment_code"] if rows else None,
        "partial": bool(adjusted["partial"]),
    }


def year_on_year(store: Store, plant_code: str, year: int) -> Row:
    """One calendar year against the previous, rainfall-adjusted."""
    checked = specs.require_whole(year, "year", 2000, 2100)
    summary = storm_compliance_reports.summary
    current = summary(store, plant_code, f"{checked}-01-01", f"{checked}-12-31")
    previous = summary(store, plant_code, f"{checked - 1}-01-01", f"{checked - 1}-12-31")

    def delta(key: str) -> float | None:
        if current[key] is None or previous[key] is None:
            return None
        return round(float(current[key]) - float(previous[key]), 4)

    return {
        "plant_code": current["plant_code"],
        "year": checked,
        "current": current,
        "previous": previous,
        "spills_delta": int(current["total_spills"]) - int(previous["total_spills"]),
        "dry_spills_delta": int(current["total_dry_spills"]) - int(previous["total_dry_spills"]),
        "duration_delta_hours": delta("total_duration_hours"),
        "rainfall_delta_mm": delta("mean_rainfall_mm"),
        "spills_per_100mm_delta": delta("spills_per_100mm"),
        "improved": (
            delta("spills_per_100mm") is not None and float(delta("spills_per_100mm") or 0) < 0
        ),
        "partial": bool(current["partial"]) or bool(previous["partial"]),
    }
