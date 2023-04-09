"""Rainfall, infiltration and wet-weather flow analysis.

Daily flow readings already carry rainfall, so this module answers the
operational question behind them: how much extra flow arrives when it
rains, and do overflows cluster on wet days? Dry-weather flow is the
baseline; anything above it on wet days is rainfall-derived infiltration
and inflow the network and plant must absorb.

All aggregation is set-based SQL. Missing flow days are reported as
partial coverage, never silently treated as zero rainfall.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store

DEFAULT_WET_THRESHOLD_MM = 1.0


def _period(since: str, until: str) -> tuple[str, str, int]:
    since_day = specs.parse_date(since, "since")
    until_day = specs.parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    return since_day.isoformat(), until_day.isoformat(), (until_day - since_day).days + 1


def _correlation(row: dict[str, Any]) -> float | None:
    """Pearson r between rainfall and flow from SQL power sums."""
    n = int(row["days"])
    if n < 3:
        return None
    sum_x = float(row["sum_rainfall"])
    sum_y = float(row["sum_flow"])
    sum_xx = float(row["sum_rainfall_sq"])
    sum_yy = float(row["sum_flow_sq"])
    sum_xy = float(row["sum_rainfall_flow"])
    numerator = n * sum_xy - sum_x * sum_y
    spread_x = n * sum_xx - sum_x * sum_x
    spread_y = n * sum_yy - sum_y * sum_y
    if spread_x <= 0 or spread_y <= 0:
        return None
    return round(numerator / math.sqrt(spread_x * spread_y), 4)


def rainfall_response(
    store: Store,
    plant_code: str,
    since: str,
    until: str,
    wet_threshold_mm: float = DEFAULT_WET_THRESHOLD_MM,
) -> dict[str, Any]:
    """Dry- versus wet-day flow, infiltration uplift and correlation."""
    plant = get_plant(store, plant_code)
    since_iso, until_iso, expected_days = _period(since, until)
    threshold = specs.require_non_negative(wet_threshold_mm, "wet_threshold_mm")
    row = store.query_one(
        "SELECT COUNT(*) AS days,"
        " SUM(CASE WHEN rainfall_mm < ? THEN 1 ELSE 0 END) AS dry_days,"
        " SUM(CASE WHEN rainfall_mm >= ? THEN 1 ELSE 0 END) AS wet_days,"
        " AVG(CASE WHEN rainfall_mm < ? THEN flow_m3 END) AS dry_mean_flow_m3,"
        " AVG(CASE WHEN rainfall_mm >= ? THEN flow_m3 END) AS wet_mean_flow_m3,"
        " COALESCE(SUM(rainfall_mm), 0) AS sum_rainfall,"
        " COALESCE(SUM(flow_m3), 0) AS sum_flow,"
        " COALESCE(SUM(rainfall_mm * rainfall_mm), 0) AS sum_rainfall_sq,"
        " COALESCE(SUM(flow_m3 * flow_m3), 0) AS sum_flow_sq,"
        " COALESCE(SUM(rainfall_mm * flow_m3), 0) AS sum_rainfall_flow,"
        " COALESCE(MAX(rainfall_mm), 0) AS peak_rainfall_mm,"
        " COALESCE(MAX(flow_m3), 0) AS peak_flow_m3,"
        " SUM(CASE WHEN flow_m3 > ? THEN 1 ELSE 0 END) AS over_design_days,"
        " SUM(CASE WHEN rainfall_mm >= ? AND flow_m3 > ? THEN 1 ELSE 0 END)"
        "   AS wet_over_design_days"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (
            threshold,
            threshold,
            threshold,
            threshold,
            plant["design_flow_m3d"],
            threshold,
            plant["design_flow_m3d"],
            plant["code"],
            since_iso,
            until_iso,
        ),
    )
    assert row is not None
    dry_mean = row["dry_mean_flow_m3"]
    wet_mean = row["wet_mean_flow_m3"]
    uplift = None
    uplift_pct = None
    if dry_mean is not None and wet_mean is not None:
        uplift = round(float(wet_mean) - float(dry_mean), 2)
        if float(dry_mean) > 0:
            uplift_pct = round(100.0 * uplift / float(dry_mean), 2)
    recorded = int(row["days"])
    return {
        "plant_code": plant["code"],
        "since": since_iso,
        "until": until_iso,
        "wet_threshold_mm": threshold,
        "expected_days": expected_days,
        "recorded_days": recorded,
        "missing_days": expected_days - recorded,
        "partial": recorded < expected_days,
        "dry_days": int(row["dry_days"] or 0),
        "wet_days": int(row["wet_days"] or 0),
        "dry_mean_flow_m3": round(float(dry_mean), 2) if dry_mean is not None else None,
        "wet_mean_flow_m3": round(float(wet_mean), 2) if wet_mean is not None else None,
        "infiltration_uplift_m3": uplift,
        "infiltration_uplift_pct": uplift_pct,
        "rainfall_flow_correlation": _correlation(row),
        "total_rainfall_mm": round(float(row["sum_rainfall"]), 2),
        "peak_rainfall_mm": float(row["peak_rainfall_mm"]),
        "peak_flow_m3": float(row["peak_flow_m3"]),
        "over_design_days": int(row["over_design_days"] or 0),
        "wet_over_design_days": int(row["wet_over_design_days"] or 0),
    }
