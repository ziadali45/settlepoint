"""Infiltration and inflow analysis from flow and rainfall.

Groundwater leaking into sewers and rainwater connected where it
should not be both arrive as flow the works must treat but nobody
produced. Comparing dry-day flow against the population-based dry
weather flow estimates base infiltration; the extra flow per
millimetre of rain measures rainfall response. Both are stated
estimates from daily totals, not a substitute for night-flow
surveys, and the output says so.
"""

from __future__ import annotations

import statistics
from typing import Any

from settlepoint import hydraulics, plants, specs
from settlepoint.store import Store

DRY_DAY_MAX_RAIN_MM = 1.0
# Rainfall response above this share of dry flow per mm is flagged.
HIGH_RESPONSE_PCT_PER_MM = 8.0


def _daily(store: Store, plant_code: str, since: str, until: str) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT reading_date, flow_m3, rainfall_mm FROM flow_readings"
        " WHERE plant_code = ? AND reading_date BETWEEN ? AND ?"
        " ORDER BY reading_date",
        (plant_code, since, until),
    )


def infiltration_report(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Dry-weather infiltration estimate and rainfall response."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    rows = _daily(store, str(plant["code"]), start, end)
    dry = [row for row in rows if float(row["rainfall_mm"]) < DRY_DAY_MAX_RAIN_MM]
    wet = [row for row in rows if float(row["rainfall_mm"]) >= DRY_DAY_MAX_RAIN_MM]
    dry_flow = statistics.median([float(row["flow_m3"]) for row in dry]) if dry else None
    catchments = store.query_all(
        "SELECT population_equivalent FROM catchments WHERE plant_code = ? AND status = 'active'",
        (plant["code"],),
    )
    population = sum(int(row["population_equivalent"]) for row in catchments)
    expected_dwf = population * hydraulics.PER_CAPITA_FLOW_L_D / 1000.0 if population else None
    infiltration = (
        dry_flow - expected_dwf if dry_flow is not None and expected_dwf is not None else None
    )
    response_per_mm = None
    wet_uplift_pct = None
    if dry_flow and wet:
        excess = sum(float(row["flow_m3"]) - dry_flow for row in wet)
        rain = sum(float(row["rainfall_mm"]) for row in wet)
        if rain > 0:
            response_per_mm = excess / rain
        wet_mean = statistics.mean([float(row["flow_m3"]) for row in wet])
        wet_uplift_pct = 100.0 * (wet_mean - dry_flow) / dry_flow
    response_pct = (
        100.0 * response_per_mm / dry_flow if response_per_mm is not None and dry_flow else None
    )
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "days": len(rows),
        "dry_days": len(dry),
        "wet_days": len(wet),
        "dry_weather_flow_m3d": round(dry_flow, 1) if dry_flow is not None else None,
        "population_equivalent": population or None,
        "expected_dwf_m3d": round(expected_dwf, 1) if expected_dwf is not None else None,
        "base_infiltration_m3d": round(infiltration, 1) if infiltration is not None else None,
        "infiltration_share_pct": round(100.0 * infiltration / dry_flow, 1)
        if infiltration is not None and dry_flow
        else None,
        "rainfall_response_m3_per_mm": round(response_per_mm, 1)
        if response_per_mm is not None
        else None,
        "rainfall_response_pct_per_mm": round(response_pct, 2)
        if response_pct is not None
        else None,
        "wet_day_uplift_pct": round(wet_uplift_pct, 1) if wet_uplift_pct is not None else None,
        "high_rainfall_response": bool(
            response_pct is not None and response_pct > HIGH_RESPONSE_PCT_PER_MM
        ),
        "method": "median dry-day flow vs population dry weather flow;"
        " rainfall response from wet-day excess over dry flow",
        "partial": dry_flow is None or expected_dwf is None or not wet,
    }


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by infiltration share and rainfall response."""
    start, end = specs.require_date_range(since, until)
    reports = [
        infiltration_report(store, str(plant["code"]), start, end)
        for plant in plants.list_plants(store)
    ]
    ranked = sorted(
        reports,
        key=lambda r: (r["infiltration_share_pct"] is None, -(r["infiltration_share_pct"] or 0.0)),
    )
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "worst_infiltration": ranked[0]["plant_code"]
        if ranked and ranked[0]["infiltration_share_pct"] is not None
        else None,
        "high_response_plants": [r["plant_code"] for r in reports if r["high_rainfall_response"]],
        "partial": not reports or any(r["partial"] for r in reports),
    }
