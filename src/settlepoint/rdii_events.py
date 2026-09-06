"""Storm events and R-values from a catchment RDII series.

A storm event is a run of wet days plus one recession day; its
RDII volume is flow above the dry-weather baseline, and the
R-value is that volume as a fraction of the rain that fell on
the catchment. Day recording and the baseline itself live in
``rdii``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import ranking, rdii, specs
from settlepoint.errors import invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store

M3_PER_MM_HA = 10.0  # one millimetre over one hectare
R_MEDIUM = 0.04
R_HIGH = 0.08


def _events(
    rows: list[dict[str, Any]], area_ha: float, baseline: float, min_rain_mm: float
) -> list[dict[str, Any]]:
    """Storm events: wet-day runs plus one recession day each."""
    by_date = {str(row["read_on"]): row for row in rows}
    events: list[dict[str, Any]] = []
    index = 0
    while index < len(rows):
        if float(rows[index]["rainfall_mm"]) < rdii.WET_RAIN_MM:
            index += 1
            continue
        run = [rows[index]]
        while index + 1 < len(rows):
            following = rows[index + 1]
            gap = (
                specs.parse_date(str(following["read_on"]), "read_on")
                - specs.parse_date(str(run[-1]["read_on"]), "read_on")
            ).days
            if gap != 1 or float(following["rainfall_mm"]) < rdii.WET_RAIN_MM:
                break
            run.append(following)
            index += 1
        index += 1
        rainfall = sum(float(row["rainfall_mm"]) for row in run)
        if rainfall < min_rain_mm:
            continue
        recession_day = (
            specs.parse_date(str(run[-1]["read_on"]), "read_on") + timedelta(days=1)
        ).isoformat()
        recession = by_date.get(recession_day)
        window = [*run, recession] if recession is not None else list(run)
        rdii_volume = sum(max(float(row["flow_m3"]) - baseline, 0.0) for row in window)
        rain_volume = rainfall * area_ha * M3_PER_MM_HA
        peak = max(window, key=lambda row: float(row["flow_m3"]))
        wettest = max(run, key=lambda row: float(row["rainfall_mm"]))
        lag = (
            specs.parse_date(str(peak["read_on"]), "read_on")
            - specs.parse_date(str(wettest["read_on"]), "read_on")
        ).days
        events.append(
            {
                "started_on": run[0]["read_on"],
                "ended_on": run[-1]["read_on"],
                "wet_days": len(run),
                "rainfall_mm": round(rainfall, 1),
                "rainfall_volume_m3": round(rain_volume, 1),
                "rdii_volume_m3": round(rdii_volume, 1),
                "r_value": round(rdii_volume / rain_volume, 4) if rain_volume else None,
                "peak_flow_m3": float(peak["flow_m3"]),
                "peak_on": peak["read_on"],
                "wettest_on": wettest["read_on"],
                "response_lag_days": lag,
                "recession_included": recession is not None,
                "partial": recession is None,
            }
        )
    return events


def storm_events(
    store: Store,
    catchment_code: str,
    since: str | None = None,
    until: str | None = None,
    min_rain_mm: float = 5.0,
) -> dict[str, Any]:
    """Storm events with RDII volume, R-value and response lag."""
    threshold = specs.require_positive(min_rain_mm, "min_rain_mm")
    if threshold > rdii.MAX_RAINFALL_MM:
        raise invalid("min_rain_mm", f"must not exceed {rdii.MAX_RAINFALL_MM:g}")
    catchment = get_catchment(store, catchment_code)
    rows = rdii._series(store, str(catchment["code"]), since, until)
    baseline = rdii._baseline(rows)
    if baseline is None:
        return {
            "catchment_code": catchment["code"],
            "baseline_m3d": None,
            "events": [],
            "reason": "no_dry_baseline",
            "partial": True,
        }
    events = _events(rows, float(catchment["area_ha"]), baseline, threshold)
    return {
        "catchment_code": catchment["code"],
        "area_ha": catchment["area_ha"],
        "baseline_m3d": round(baseline, 1),
        "min_rain_mm": threshold,
        "events": events,
        "reason": None,
        "partial": len(rdii._dry_days(rows)) < rdii.MIN_DRY_DAYS
        or not events
        or any(event["partial"] for event in events),
    }


def _priority(r_value: float | None) -> str:
    if r_value is None:
        return "unknown"
    if r_value >= R_HIGH:
        return "high"
    return "medium" if r_value >= R_MEDIUM else "low"


def catchment_summary(
    store: Store,
    catchment_code: str,
    since: str | None = None,
    until: str | None = None,
    storm_threshold_mm: float = 5.0,
) -> dict[str, Any]:
    """Overall R-value and rehabilitation priority for a catchment."""
    catchment = get_catchment(store, catchment_code)
    report = storm_events(store, str(catchment["code"]), since, until, storm_threshold_mm)
    events = report["events"]
    rdii_total = sum(float(event["rdii_volume_m3"]) for event in events)
    rain_volume = sum(float(event["rainfall_volume_m3"]) for event in events)
    r_value = round(rdii_total / rain_volume, 4) if rain_volume else None
    lags = [float(event["response_lag_days"]) for event in events]
    priority = _priority(r_value)
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "area_ha": catchment["area_ha"],
        "baseline_m3d": report["baseline_m3d"],
        "storm_events": len(events),
        "rdii_volume_m3": round(rdii_total, 1),
        "rainfall_volume_m3": round(rain_volume, 1),
        "r_value": r_value,
        "worst_event_r_value": max((float(event["r_value"]) for event in events), default=None),
        "mean_response_lag_days": ranking.mean(lags, 2),
        "rehabilitation_priority": priority,
        "rehabilitation_flag": priority in ("high", "medium"),
        "partial": bool(report["partial"]),
    }
