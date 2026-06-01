"""Laboratory SLA reporting: on-time rates, trend and plant ranking.

Policies and job lifecycle live in ``lab_sla``; every figure here
is derived from the persisted jobs and their snapshotted due
times, so a later policy change never restates history.
"""

from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Any

from settlepoint import lab_sla, plants, ranking, specs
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
        # Identifier allowlist: the column name is interpolated, so
        # only these two literal groupings may ever reach the SQL.
        if column not in ("priority", "parameter"):
            raise ValueError(f"unsupported breach grouping: {column}")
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


def backlog(store: Store, plant_code: str, as_of: str | None = None) -> dict[str, Any]:
    """Open jobs by age bucket, with overdue and oldest named."""
    plant = plants.get_plant(store, plant_code)
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    stamp = specs.format_datetime(moment)
    age = "(julianday(?) - julianday(received_at)) * 24"
    row = (
        store.query_one(
            f"SELECT COUNT(*) AS open_jobs, SUM(due_at < ?) AS overdue,"
            f" SUM({age} < 24) AS under_1d, SUM({age} >= 24 AND {age} < 72) AS d1_3,"
            f" SUM({age} >= 72 AND {age} < 168) AS d3_7, SUM({age} >= 168) AS over_7d,"
            f" MAX({age}) AS oldest_hours FROM lab_jobs WHERE plant_code = ?"
            " AND status IN ('received', 'in_analysis')",
            (stamp, stamp, stamp, stamp, stamp, stamp, stamp, stamp, plant["code"]),
        )
        or {}
    )
    oldest = store.query_one(
        "SELECT code FROM lab_jobs WHERE plant_code = ?"
        " AND status IN ('received', 'in_analysis') ORDER BY received_at, code LIMIT 1",
        (plant["code"],),
    )
    by_priority = {
        str(item["priority"]): int(item["n"])
        for item in store.query_all(
            "SELECT priority, COUNT(*) AS n FROM lab_jobs WHERE plant_code = ?"
            " AND status IN ('received', 'in_analysis') GROUP BY priority",
            (plant["code"],),
        )
    }
    buckets = {"under_1d": "under_1d", "1_to_3d": "d1_3", "3_to_7d": "d3_7", "over_7d": "over_7d"}
    oldest_hours = row.get("oldest_hours")
    return {
        "plant_code": plant["code"],
        "as_of": stamp,
        "open_jobs": int(row.get("open_jobs") or 0),
        "overdue": int(row.get("overdue") or 0),
        "age_buckets": {name: int(row.get(key) or 0) for name, key in buckets.items()},
        "by_priority": by_priority,
        "oldest_job": oldest["code"] if oldest else None,
        "oldest_age_hours": round(float(oldest_hours), 2) if oldest_hours is not None else None,
        "partial": not row.get("open_jobs"),
    }


def breach_forecast(
    store: Store, plant_code: str, as_of: str | None = None, horizon_hours: float = 24.0
) -> dict[str, Any]:
    """Open jobs already breaching or due within the horizon.

    Risk is high when overdue or under four hours remain (a job
    not yet started then has almost no analysis window left),
    medium when due inside the horizon.
    """
    plant = plants.get_plant(store, plant_code)
    horizon = specs.require_positive(horizon_hours, "horizon_hours")
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    rows = store.query_all(
        "SELECT * FROM lab_jobs WHERE plant_code = ?"
        " AND status IN ('received', 'in_analysis') AND due_at <= ?"
        " ORDER BY due_at, code",
        (plant["code"], specs.format_datetime(moment + timedelta(hours=horizon))),
    )
    at_risk = []
    for row in rows:
        verdict = lab_sla.verdict(row, moment)
        remaining = float(verdict["remaining_hours"])
        at_risk.append(
            {
                "code": row["code"],
                "status": row["status"],
                "priority": row["priority"],
                "parameter": row["parameter"],
                "due_at": row["due_at"],
                "remaining_hours": remaining,
                "risk": "high" if remaining <= 4 else "medium",
            }
        )
    return {
        "plant_code": plant["code"],
        "as_of": specs.format_datetime(moment),
        "horizon_hours": horizon,
        "at_risk": at_risk,
        "overdue": sum(1 for item in at_risk if float(item["remaining_hours"]) < 0),
        "high_risk": sum(1 for item in at_risk if item["risk"] == "high"),
        "partial": False,
    }
