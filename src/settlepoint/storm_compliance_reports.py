"""Storm compliance reporting across catchments and periods.

Live reports recompute from overflow events and monitor days; the
frozen return in ``storm_compliance`` is the submitted record.
Rainfall adjustment divides spills by the rain that actually fell
on the catchment, so a wet year is not judged like a dry one, and
completeness scoring states how much of a return rests on measured
monitor coverage, known durations and resolved checks.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, specs, storm_compliance, storm_compliance_workflow
from settlepoint.plants import get_plant
from settlepoint.store import Store

Row = dict[str, Any]


def _plant_catchments(store: Store, plant_code: str) -> list[str]:
    plant = get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT code FROM catchments WHERE plant_code = ?"
        " AND status <> 'decommissioned' ORDER BY code",
        (plant["code"],),
    )
    return [str(row["code"]) for row in rows]


def classification_report(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """One catchment judged against the target in force at period end."""
    stats = storm_compliance.catchment_stats(store, catchment_code, since, until)
    target = storm_compliance.target_in_force(
        store, str(stats["catchment_code"]), str(stats["until"])
    )
    verdict = storm_compliance.classify(
        int(stats["spills"]), float(stats["total_duration_hours"]), int(stats["dry_spills"]), target
    )
    headroom = None
    if target is not None:
        headroom = {
            "spills": int(target["max_spills"]) - int(stats["spills"]),
            "duration_hours": round(
                float(target["max_duration_hours"]) - float(stats["total_duration_hours"]), 3
            ),
            "dry_spills": int(target["max_dry_spills"]) - int(stats["dry_spills"]),
        }
    return {
        **stats,
        "target": target,
        "classification": verdict,
        "headroom": headroom,
        "partial": bool(stats["partial"]) or target is None,
    }


def rainfall_adjusted(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Spills and duration per 100mm of rain, per catchment and plant.

    Plant rainfall is the mean catchment total, not the sum: rain
    falls on every catchment at once, so summing would dilute the
    rate by the number of gauges.
    """
    plant = get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    rows = [
        storm_compliance.catchment_stats(store, code, start, end)
        for code in _plant_catchments(store, str(plant["code"]))
    ]
    spills = sum(int(row["spills"]) for row in rows)
    duration = round(sum(float(row["total_duration_hours"]) for row in rows), 3)
    mean_rainfall = ranking.mean([float(row["rainfall_mm"]) for row in rows], digits=3)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "catchments": rows,
        "total_spills": spills,
        "total_dry_spills": sum(int(row["dry_spills"]) for row in rows),
        "total_duration_hours": duration,
        "total_volume_m3": round(sum(float(row["volume_m3"]) for row in rows), 3),
        "mean_rainfall_mm": mean_rainfall,
        "spills_per_100mm": (round(100.0 * spills / mean_rainfall, 4) if mean_rainfall else None),
        "duration_per_100mm": (
            round(100.0 * duration / mean_rainfall, 4) if mean_rainfall else None
        ),
        "worst_catchment": (
            max(rows, key=lambda row: int(row["spills"]))["catchment_code"] if rows else None
        ),
        "partial": not rows or any(bool(row["partial"]) for row in rows),
    }


def completeness_report(store: Store, period_code: str) -> Row:
    """Score a frozen return: coverage, durations and checklist.

    Weights are stated in the payload so the score reproduces:
    half monitor coverage, three-tenths known durations, two-tenths
    resolved checks. An unfrozen period scores ``None`` and is
    partial rather than zero, which would claim measured failure.
    """
    period = storm_compliance.get_period(store, period_code)
    snapshots = period["snapshots"]
    checks = period["checks"]
    resolved = sum(1 for check in checks if check["status"] in ("pass", "waived"))
    total_spills = int(period["total_spills"])
    missing = sum(int(snap["missing_duration"]) for snap in snapshots)
    duration_pct = ranking.pct(total_spills - missing, total_spills)
    coverage = period["mean_completeness_pct"]
    check_pct = ranking.pct(resolved, len(storm_compliance_workflow.CHECK_KEYS))
    score = None
    if snapshots:
        score = round(
            0.5 * float(coverage or 0.0)
            + 0.3 * (100.0 if duration_pct is None else duration_pct)
            + 0.2 * float(check_pct or 0.0),
            2,
        )
    return {
        "period_code": period["code"],
        "plant_code": period["plant_code"],
        "status": period["status"],
        "catchments": len(snapshots),
        "monitor_coverage_pct": coverage,
        "duration_known_pct": duration_pct,
        "checks_resolved": resolved,
        "checks_total": len(storm_compliance_workflow.CHECK_KEYS),
        "checks_resolved_pct": check_pct,
        "missing_duration": missing,
        "unclassified": period["classifications"]["unclassified"],
        "weights": {"monitor_coverage": 0.5, "duration_known": 0.3, "checks": 0.2},
        "score_pct": score,
        "partial": score is None or score < storm_compliance.COMPLETENESS_FLOOR_PCT,
    }
