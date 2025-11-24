"""Laboratory SLA reporting: on-time rates, trend and plant ranking.

Policies and job lifecycle live in ``lab_sla``; every figure here
is derived from the persisted jobs and their snapshotted due
times, so a later policy change never restates history.
"""

from __future__ import annotations

import statistics
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.store import Store

_TURNAROUND = "(julianday(reported_at) - julianday(received_at)) * 24"


def sla_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """On-time rate and turnaround for jobs received in a period.

    Counts and the mean aggregate in SQL; only the reported
    turnaround values are fetched, because SQLite has no median.
    """
    plant = plants.get_plant(store, plant_code)
    lo, lo2, hi, hi2 = specs.optional_date_range(since, until)
    where = (
        "plant_code = ? AND (? IS NULL OR substr(received_at, 1, 10) >= ?)"
        " AND (? IS NULL OR substr(received_at, 1, 10) <= ?)"
    )
    params = (plant["code"], lo, lo2, hi, hi2)
    row = (
        store.query_one(
            f"SELECT COUNT(*) AS jobs,"
            f" SUM(status = 'reported') AS reported,"
            f" SUM(status = 'cancelled') AS cancelled,"
            f" SUM(status IN ('received', 'in_analysis')) AS open_jobs,"
            f" SUM(status = 'reported' AND reported_at <= due_at) AS on_time,"
            f" SUM(status = 'reported' AND reported_at > due_at) AS breaches,"
            f" AVG(CASE WHEN status = 'reported' THEN {_TURNAROUND} END) AS mean_hours"
            f" FROM lab_jobs WHERE {where}",
            params,
        )
        or {}
    )
    hours = [
        float(item["hours"])
        for item in store.query_all(
            f"SELECT {_TURNAROUND} AS hours FROM lab_jobs WHERE {where} AND status = 'reported'",
            params,
        )
    ]

    def breaches_by(column: str) -> dict[str, int]:
        rows = store.query_all(
            f"SELECT {column} AS key, COUNT(*) AS n FROM lab_jobs WHERE {where}"
            f" AND status = 'reported' AND reported_at > due_at GROUP BY {column}",
            params,
        )
        return {str(item["key"]): int(item["n"]) for item in rows}

    reported = int(row.get("reported") or 0)
    on_time = int(row.get("on_time") or 0)
    mean = row.get("mean_hours")
    return {
        "plant_code": plant["code"],
        "jobs": int(row.get("jobs") or 0),
        "reported": reported,
        "cancelled": int(row.get("cancelled") or 0),
        "open_jobs": int(row.get("open_jobs") or 0),
        "on_time": on_time,
        "breaches": int(row.get("breaches") or 0),
        "on_time_pct": ranking.pct(on_time, reported),
        "mean_turnaround_hours": round(float(mean), 2) if mean is not None else None,
        "median_turnaround_hours": round(statistics.median(hours), 2) if hours else None,
        "breaches_by_priority": breaches_by("priority"),
        "breaches_by_parameter": breaches_by("parameter"),
        "partial": reported == 0,
    }


def sla_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly reported cohort: on-time rate and mean turnaround."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(received_at, 1, 7) AS month, COUNT(*) AS reported,"
        " SUM(reported_at <= due_at) AS on_time,"
        f" AVG({_TURNAROUND}) AS mean_hours FROM lab_jobs"
        " WHERE plant_code = ? AND status = 'reported'"
        " GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "reported": int(row["reported"]),
            "on_time": int(row["on_time"] or 0),
            "on_time_pct": ranking.pct(int(row["on_time"] or 0), int(row["reported"])),
            "mean_turnaround_hours": round(float(row["mean_hours"]), 2),
        }
        for row in rows
    ]
    return {"plant_code": plant["code"], "months": months, "partial": not months}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by on-time reporting percentage."""
    return ranking.compare_plants(store, since, until, sla_summary, "on_time_pct", "best_on_time")
