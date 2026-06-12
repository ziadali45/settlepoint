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

from settlepoint import (
    queries,
    ranking,
    specs,
    spill_compliance,
    storm_compliance,
    storm_compliance_workflow,
    storm_periods,
)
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
    period = storm_periods.get_period(store, period_code)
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


def dry_spills(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Dry-weather spills of a plant with their investigation state."""
    plant = get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    rows = store.query_all(
        "SELECT o.code, o.catchment_code, o.started_at, o.ended_at, o.cause,"
        " o.status, o.estimated_volume_m3,"
        " i.code AS investigation_code, i.status AS investigation_status"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " LEFT JOIN storm_investigations i ON i.overflow_code = o.code"
        "   AND i.status <> 'closed'"
        " WHERE c.plant_code = ? AND o.cause IN (?, ?, ?, ?)"
        " AND date(o.started_at) BETWEEN ? AND ?"
        " ORDER BY o.started_at, o.code",
        (plant["code"], *spill_compliance.DRY_WEATHER_CAUSES, start, end),
    )
    uninvestigated = [row for row in rows if row["investigation_code"] is None]
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "dry_spills": len(rows),
        "uninvestigated": len(uninvestigated),
        "uninvestigated_codes": [row["code"] for row in uninvestigated],
        "events": rows,
        "partial": bool(uninvestigated),
    }


def watchlist(
    store: Store, plant_code: str, since: str, until: str, *, as_of: str | None = None
) -> Row:
    """Everything about a plant's storm compliance needing attention.

    Breaching and at-risk catchments, missing event durations,
    monitor coverage below the floor, uninvestigated dry spills,
    overdue investigations and overdue unsubmitted returns, worst
    first. An empty watchlist is a clean answer, not partial.
    """
    plant = get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    today = specs.as_of_day(as_of).isoformat()
    items: list[Row] = []
    for code in _plant_catchments(store, str(plant["code"])):
        report = classification_report(store, code, start, end)
        if report["classification"] in ("breach", "at_risk", "unclassified"):
            items.append(
                {
                    "kind": f"classification_{report['classification']}",
                    "catchment_code": code,
                    "spills": report["spills"],
                    "dry_spills": report["dry_spills"],
                    "severity": {"breach": 0, "at_risk": 2, "unclassified": 3}[
                        str(report["classification"])
                    ],
                }
            )
        if int(report["missing_duration"]) > 0:
            items.append(
                {
                    "kind": "missing_duration",
                    "catchment_code": code,
                    "events": report["missing_duration"],
                    "severity": 1,
                }
            )
        if float(report["completeness_pct"]) < storm_compliance.COMPLETENESS_FLOOR_PCT:
            items.append(
                {
                    "kind": "monitor_coverage",
                    "catchment_code": code,
                    "completeness_pct": report["completeness_pct"],
                    "severity": 2,
                }
            )
    dry = dry_spills(store, str(plant["code"]), start, end)
    for code in dry["uninvestigated_codes"]:
        items.append({"kind": "uninvestigated_dry_spill", "overflow_code": code, "severity": 1})
    overdue_cases = store.query_all(
        "SELECT i.code, i.due_on FROM storm_investigations i"
        " JOIN overflow_events o ON o.code = i.overflow_code"
        " JOIN catchments c ON c.code = o.catchment_code"
        " WHERE c.plant_code = ? AND i.status <> 'closed' AND i.due_on < ?"
        " ORDER BY i.due_on, i.code",
        (plant["code"], today),
    )
    for case in overdue_cases:
        items.append(
            {
                "kind": "overdue_investigation",
                "investigation_code": case["code"],
                "due_on": case["due_on"],
                "severity": 1,
            }
        )
    overdue_returns = store.query_all(
        "SELECT code, due_on, status FROM storm_return_periods"
        " WHERE plant_code = ? AND status NOT IN ('submitted', 'superseded')"
        " AND due_on < ? ORDER BY due_on, code",
        (plant["code"], today),
    )
    for period in overdue_returns:
        items.append(
            {
                "kind": "overdue_return",
                "period_code": period["code"],
                "due_on": period["due_on"],
                "status": period["status"],
                "severity": 0,
            }
        )
    items.sort(key=lambda item: (int(item["severity"]), str(item["kind"])))
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "as_of": today,
        "items": items,
        "count": len(items),
        "partial": bool(items),
    }


def summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Plant storm compliance over a window, classifications included."""
    adjusted = rainfall_adjusted(store, plant_code, since, until)
    verdicts = [
        classification_report(store, str(row["catchment_code"]), since, until)
        for row in adjusted["catchments"]
    ]
    classifications = {
        name: sum(1 for row in verdicts if row["classification"] == name)
        for name in storm_compliance.CLASSIFICATIONS
    }
    returns = store.query_one_required(
        "SELECT COUNT(*) AS periods,"
        " SUM(CASE WHEN status = 'submitted' THEN 1 ELSE 0 END) AS submitted,"
        " SUM(CASE WHEN status = 'submitted' AND submitted_on > due_on"
        "   THEN 1 ELSE 0 END) AS submitted_late"
        " FROM storm_return_periods WHERE plant_code = ?"
        " AND period_start >= ? AND period_end <= ?"
        " AND status <> 'superseded'",
        (adjusted["plant_code"], adjusted["since"], adjusted["until"]),
    )
    return {
        **adjusted,
        "classifications": classifications,
        "mean_completeness_pct": ranking.mean(
            [float(row["completeness_pct"]) for row in verdicts], digits=2
        ),
        "return_periods": int(returns["periods"]),
        "returns_submitted": int(returns["submitted"] or 0),
        "returns_submitted_late": int(returns["submitted_late"] or 0),
        "partial": bool(adjusted["partial"]) or classifications["unclassified"] > 0,
    }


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
        summary,
        "spills_per_100mm",
        "best_rainfall_adjusted",
        higher_is_better=False,
    )


def catchment_compare(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Rank one plant's catchments by rainfall-adjusted spills."""
    adjusted = rainfall_adjusted(store, plant_code, since, until)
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
