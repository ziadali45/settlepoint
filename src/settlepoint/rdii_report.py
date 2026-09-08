"""Seasonal RDII patterns and catchment rehabilitation ranking.

``rdii`` and ``rdii_events`` measure one catchment; this module
compares. Seasonal summaries show whether infiltration is a
winter groundwater problem or a summer storm problem, and the
ranking orders catchments by R-value so rehabilitation money
goes where the rain actually enters the sewer.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, rdii, rdii_events, specs
from settlepoint.network import get_catchment, list_catchments
from settlepoint.store import Store

_SEASONS = ("winter", "spring", "summer", "autumn")
_MONTH_SEASON = {
    12: "winter",
    1: "winter",
    2: "winter",
    3: "spring",
    4: "spring",
    5: "spring",
    6: "summer",
    7: "summer",
    8: "summer",
    9: "autumn",
    10: "autumn",
    11: "autumn",
}


def seasonal_summary(
    store: Store, catchment_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Rainfall, excess flow and seasonal R-value by season.

    Seasonal R divides excess flow on rainy days by all rain that
    fell in the season; it is cruder than the event R-value, which
    is why both are reported rather than blended.
    """
    catchment = get_catchment(store, catchment_code)
    days = rdii.list_days(store, str(catchment["code"]), since, until)
    baseline = rdii.baseline_report(store, str(catchment["code"]), since, until)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for day in days:
        grouped.setdefault(_MONTH_SEASON[int(str(day["read_on"])[5:7])], []).append(day)
    seasons: list[dict[str, Any]] = []
    for name in _SEASONS:
        rows = grouped.get(name)
        if not rows:
            continue
        rainfall = sum(float(row["rainfall_mm"]) for row in rows)
        rain_volume = rainfall * float(catchment["area_ha"]) * rdii_events.M3_PER_MM_HA
        excess = sum(
            max(float(row["excess_m3"]), 0.0)
            for row in rows
            if row["excess_m3"] is not None and float(row["rainfall_mm"]) >= rdii.DRY_RAIN_MM
        )
        seasons.append(
            {
                "season": name,
                "days": len(rows),
                "rainfall_mm": round(rainfall, 1),
                "mean_flow_m3d": ranking.mean(ranking.field_values(rows, "flow_m3"), 1),
                "excess_volume_m3": round(excess, 1),
                "rainfall_volume_m3": round(rain_volume, 1),
                "seasonal_r_value": round(excess / rain_volume, 4) if rain_volume else None,
                "wet_days": sum(1 for row in rows if row["day_type"] == "wet"),
            }
        )
    wettest = max(seasons, key=lambda entry: entry["rainfall_mm"], default=None)
    return {
        "catchment_code": catchment["code"],
        "baseline_m3d": baseline["baseline_m3d"],
        "seasons": seasons,
        "wettest_season": wettest["season"] if wettest else None,
        "partial": not seasons or bool(baseline["partial"]),
    }


def rank_catchments(
    store: Store,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
    min_rain_mm: float = 5.0,
) -> dict[str, Any]:
    """Catchments ranked by R-value, rehabilitation need first.

    Catchments without a measurable R-value sort last and are
    named partial rather than silently treated as sound.
    """
    plant = specs.optional_code(plant_code, "plant")
    summaries = [
        rdii_events.catchment_summary(store, str(catchment["code"]), since, until, min_rain_mm)
        for catchment in list_catchments(store, plant)
    ]
    summaries.sort(
        key=lambda entry: (
            entry["r_value"] is None,
            -(float(entry["r_value"]) if entry["r_value"] is not None else 0.0),
            entry["catchment_code"],
        )
    )
    for position, entry in enumerate(summaries, start=1):
        entry["rank"] = position
    flagged = [entry["catchment_code"] for entry in summaries if entry["rehabilitation_flag"]]
    return {
        "plant_code": plant,
        "catchments": summaries,
        "rehabilitation_candidates": flagged,
        "highest_r_catchment": summaries[0]["catchment_code"]
        if summaries and summaries[0]["r_value"] is not None
        else None,
        "partial": not summaries or any(entry["partial"] for entry in summaries),
    }


# Rainfall bands for the response curve, in millimetres per event.
_RESPONSE_BANDS = ((5.0, 10.0, "small"), (10.0, 20.0, "medium"), (20.0, None, "large"))


def response_curve(
    store: Store, catchment_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """R-value by storm size: does the catchment saturate?

    A rising R with storm size suggests direct inflow connections
    that only spill in large events; a flat R suggests steady
    infiltration paths. Pooled R per band keeps one small storm
    from outweighing a large one.
    """
    catchment = get_catchment(store, catchment_code)
    report = rdii_events.storm_events(store, str(catchment["code"]), since, until)
    bands: list[dict[str, Any]] = []
    for low, high, label in _RESPONSE_BANDS:
        events = [
            event
            for event in report["events"]
            if float(event["rainfall_mm"]) >= low
            and (high is None or float(event["rainfall_mm"]) < high)
        ]
        if not events:
            continue
        rdii_total = sum(float(event["rdii_volume_m3"]) for event in events)
        rain_volume = sum(float(event["rainfall_volume_m3"]) for event in events)
        bands.append(
            {
                "band": label,
                "min_rain_mm": low,
                "max_rain_mm": high,
                "events": len(events),
                "mean_rainfall_mm": ranking.mean(ranking.field_values(events, "rainfall_mm"), 1),
                "rdii_volume_m3": round(rdii_total, 1),
                "r_value": round(rdii_total / rain_volume, 4) if rain_volume else None,
                "mean_response_lag_days": ranking.mean(
                    [float(event["response_lag_days"]) for event in events], 2
                ),
            }
        )
    measured = [band for band in bands if band["r_value"] is not None]
    return {
        "catchment_code": catchment["code"],
        "bands": bands,
        "r_rises_with_storm_size": len(measured) >= 2
        and float(measured[-1]["r_value"]) > float(measured[0]["r_value"]),
        "partial": bool(report["partial"]) or len(measured) < 2,
    }
