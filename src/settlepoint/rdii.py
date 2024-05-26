"""Rainfall-derived inflow and infiltration (RDII) by catchment.

Plant flow readings mix every catchment together, so RDII is
measured where it enters: a daily flow and rainfall series per
catchment. Dry-weather flow is the median of days with negligible
rain and a dry day before them, which excludes storm recession
from the baseline. A storm event is a run of wet days plus one
recession day; its RDII volume is flow above baseline, and the
R-value is that volume as a fraction of the rain that fell on
the catchment. R is the rehabilitation signal: it states how
much of the rain ends up in the sewer.
"""

from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Any

from settlepoint import hydraulics, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

# Below this a day is dry; at or above the wet threshold it can
# belong to a storm event. Between them is damp: neither baseline
# nor event, because light rain on a wet catchment still responds.
DRY_RAIN_MM = 1.0
WET_RAIN_MM = 2.0
MIN_DRY_DAYS = 7
MAX_RAINFALL_MM = 500.0
# R-values at or above these fractions flag rehabilitation need.
R_MEDIUM = 0.04
R_HIGH = 0.08
# One millimetre of rain over one hectare is ten cubic metres.
M3_PER_MM_HA = 10.0


def _series(
    store: Store, catchment_code: str, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT * FROM catchment_daily_flows WHERE catchment_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on",
        (catchment_code, *specs.optional_date_range(since, until)),
    )


def _dry_days(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dry days with a dry antecedent day inside the series.

    The first recorded day is excluded: its antecedent weather is
    unknown, and a recession day masquerading as dry weather
    inflates the baseline every later excess is measured against.
    """
    by_date = {str(row["read_on"]): row for row in rows}
    dry = []
    for row in rows:
        if float(row["rainfall_mm"]) >= DRY_RAIN_MM:
            continue
        previous = (
            specs.parse_date(str(row["read_on"]), "read_on") - timedelta(days=1)
        ).isoformat()
        antecedent = by_date.get(previous)
        if antecedent is not None and float(antecedent["rainfall_mm"]) < DRY_RAIN_MM:
            dry.append(row)
    return dry


def _baseline(rows: list[dict[str, Any]]) -> float | None:
    dry = _dry_days(rows)
    if not dry:
        return None
    return statistics.median([float(row["flow_m3"]) for row in dry])


def _day_type(rainfall_mm: float) -> str:
    if rainfall_mm < DRY_RAIN_MM:
        return "dry"
    return "wet" if rainfall_mm >= WET_RAIN_MM else "damp"


def record_day(
    store: Store,
    actor: str | None,
    catchment_code: str,
    read_on: str,
    flow_m3: float,
    rainfall_mm: float,
    peak_flow_m3d: float | None = None,
) -> dict[str, Any]:
    """Record one catchment day of flow and rainfall."""
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    flow = specs.require_non_negative(flow_m3, "flow_m3")
    rain = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    if rain > MAX_RAINFALL_MM:
        raise invalid("rainfall_mm", f"must not exceed {MAX_RAINFALL_MM:g} in one day")
    peak = (
        specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
        if peak_flow_m3d is not None
        else None
    )
    if peak is not None and peak < flow:
        raise invalid("peak_flow_m3d", "peak rate cannot be below the day's mean flow")
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        existing = store.query_one(
            "SELECT 1 AS x FROM catchment_daily_flows WHERE catchment_code = ? AND read_on = ?",
            (catchment["code"], day),
        )
        if existing is not None:
            raise duplicate("catchment daily flow", f"{catchment['code']}/{day}")
        store.execute(
            "INSERT INTO catchment_daily_flows (catchment_code, read_on, flow_m3,"
            " rainfall_mm, peak_flow_m3d, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (catchment["code"], day, flow, rain, peak, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "record", "catchment_daily_flow", str(catchment["code"]), day)
    return {
        "catchment_code": catchment["code"],
        "read_on": day,
        "flow_m3": flow,
        "rainfall_mm": rain,
        "peak_flow_m3d": peak,
        "peak_factor": round(peak / flow, 3) if peak is not None and flow else None,
        "day_type": _day_type(rain),
    }


def list_days(
    store: Store, catchment_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    """Daily series with each day's excess over the dry baseline."""
    catchment = get_catchment(store, catchment_code)
    rows = _series(store, str(catchment["code"]), since, until)
    # Excess is measured against the catchment baseline from the
    # whole series up to `until`, not the listed window alone: a
    # storm week contains no dry days to baseline itself against.
    baseline = _baseline(_series(store, str(catchment["code"]), None, until))
    return [
        {
            **row,
            "day_type": _day_type(float(row["rainfall_mm"])),
            "excess_m3": round(float(row["flow_m3"]) - baseline, 1)
            if baseline is not None
            else None,
        }
        for row in rows
    ]


def baseline_report(
    store: Store, catchment_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Dry-weather baseline against the population-based estimate.

    Flow above what the population should produce is base
    infiltration: groundwater entering through defective joints
    even when it has not rained.
    """
    catchment = get_catchment(store, catchment_code)
    rows = _series(store, str(catchment["code"]), since, until)
    dry = _dry_days(rows)
    flows = [float(row["flow_m3"]) for row in dry]
    baseline = statistics.median(flows) if flows else None
    population = int(catchment["population_equivalent"])
    expected = population * hydraulics.PER_CAPITA_FLOW_L_D / 1000.0 if population else None
    infiltration = baseline - expected if baseline is not None and expected is not None else None
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "days": len(rows),
        "dry_days": len(dry),
        "baseline_m3d": round(baseline, 1) if baseline is not None else None,
        "dry_mean_m3d": ranking.mean(flows, 1),
        "dry_min_m3d": round(min(flows), 1) if flows else None,
        "dry_max_m3d": round(max(flows), 1) if flows else None,
        "population_equivalent": population or None,
        "expected_dwf_m3d": round(expected, 1) if expected is not None else None,
        "base_infiltration_m3d": round(infiltration, 1) if infiltration is not None else None,
        "infiltration_share_pct": ranking.pct(infiltration, baseline)
        if infiltration is not None and baseline
        else None,
        "partial": len(dry) < MIN_DRY_DAYS or expected is None,
    }


def _events(
    rows: list[dict[str, Any]], area_ha: float, baseline: float, min_rain_mm: float
) -> list[dict[str, Any]]:
    """Storm events: wet-day runs plus one recession day each."""
    by_date = {str(row["read_on"]): row for row in rows}
    events: list[dict[str, Any]] = []
    index = 0
    while index < len(rows):
        if float(rows[index]["rainfall_mm"]) < WET_RAIN_MM:
            index += 1
            continue
        run = [rows[index]]
        while index + 1 < len(rows):
            following = rows[index + 1]
            gap = (
                specs.parse_date(str(following["read_on"]), "read_on")
                - specs.parse_date(str(run[-1]["read_on"]), "read_on")
            ).days
            if gap != 1 or float(following["rainfall_mm"]) < WET_RAIN_MM:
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
    if threshold > MAX_RAINFALL_MM:
        raise invalid("min_rain_mm", f"must not exceed {MAX_RAINFALL_MM:g}")
    catchment = get_catchment(store, catchment_code)
    rows = _series(store, str(catchment["code"]), since, until)
    baseline = _baseline(rows)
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
        "partial": len(_dry_days(rows)) < MIN_DRY_DAYS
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
    min_rain_mm: float = 5.0,
) -> dict[str, Any]:
    """Overall R-value and rehabilitation priority for a catchment."""
    catchment = get_catchment(store, catchment_code)
    report = storm_events(store, str(catchment["code"]), since, until, min_rain_mm)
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
