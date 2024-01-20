"""Laboratory sample turnaround service levels.

A result that arrives after the decision it was meant to inform
is a breach, however accurate it is. Policies state the
turnaround hours owed per plant and priority from an effective
date; receiving a sample snapshots the policy in force that day
into a due time, so later policy changes never move a deadline
already promised. Jobs move received -> in_analysis -> reported
(or cancelled from either open state), and every verdict is
measured against the snapshotted due time.
"""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

TRANSITIONS: dict[str, tuple[str, ...]] = {
    "received": ("in_analysis", "cancelled"),
    "in_analysis": ("reported", "cancelled"),
    "reported": (),
    "cancelled": (),
}
OPEN_STATUSES = ("received", "in_analysis")


def create_policy(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    priority: str,
    turnaround_hours: float,
    effective_from: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    priority = specs.require_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    hours = specs.require_positive(turnaround_hours, "turnaround_hours")
    if hours > 24 * 90:
        raise invalid("turnaround_hours", "must be at most 2160 (90 days)")
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("lab_sla_policies", code):
            raise duplicate("lab SLA policy", code)
        store.execute(
            "INSERT INTO lab_sla_policies (code, plant_code, name,"
            " turnaround_hours, priority, effective_from, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                name,
                hours,
                priority,
                day,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "lab_sla_policy", code, str(plant["code"]))
    return store.fetch_code("lab_sla_policies", "lab SLA policy", code)


def list_policies(
    store: Store, plant_code: str | None = None, priority: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    level = specs.optional_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    return store.query_all(
        "SELECT * FROM lab_sla_policies"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR priority = ?)"
        " ORDER BY plant_code, priority, effective_from, code",
        (plant, plant, level, level),
    )


def policy_in_force(
    store: Store, plant_code: str, priority: str, on_date: str
) -> dict[str, Any] | None:
    """Latest policy effective on or before a date, for one priority."""
    level = specs.require_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    day = specs.parse_date(on_date, "on_date").isoformat()
    plant = plants.get_plant(store, plant_code)
    return store.query_one(
        "SELECT * FROM lab_sla_policies WHERE plant_code = ? AND priority = ?"
        " AND effective_from <= ? ORDER BY effective_from DESC, code DESC LIMIT 1",
        (plant["code"], level, day),
    )


def receive_job(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    sample_ref: str,
    parameter: str,
    priority: str,
    received_at: str,
) -> dict[str, Any]:
    """Receive a sample; due time snapshots the policy in force."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    sample_ref = specs.require_text(sample_ref, "sample_ref")
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    level = specs.require_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    received = specs.parse_datetime(received_at, "received_at")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("lab_jobs", code):
            raise duplicate("lab job", code)
        policy = policy_in_force(store, str(plant["code"]), level, received.date().isoformat())
        if policy is None:
            raise conflict(f"no {level} lab SLA policy in force at {plant['code']}")
        hours = float(policy["turnaround_hours"])
        store.execute(
            "INSERT INTO lab_jobs (code, plant_code, policy_code, sample_ref,"
            " parameter, priority, turnaround_hours, received_at, due_at,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'received', ?)",
            (
                code,
                plant["code"],
                policy["code"],
                sample_ref,
                parameter,
                level,
                hours,
                specs.format_datetime(received),
                specs.format_datetime(received + timedelta(hours=hours)),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "receive", "lab_job", code, str(policy["code"]))
    return get_job(store, code)


def _hours_between(start: datetime, end: datetime) -> float:
    return round((end - start).total_seconds() / 3600.0, 2)


def _verdict(row: dict[str, Any], as_of: datetime) -> dict[str, Any]:
    received = specs.parse_datetime(str(row["received_at"]), "received_at")
    due = specs.parse_datetime(str(row["due_at"]), "due_at")
    stamp = row["reported_at"] or row["cancelled_at"]
    end = specs.parse_datetime(str(stamp), "reported_at") if stamp else as_of
    breach = end > due and row["status"] != "cancelled"
    return {
        "elapsed_hours": _hours_between(received, end),
        "remaining_hours": _hours_between(end, due),
        "breach": breach,
        "on_time": (not breach) if row["status"] == "reported" else None,
        "overdue_hours": _hours_between(due, end) if breach else 0.0,
    }


def get_job(store: Store, code: str, as_of: str | None = None) -> dict[str, Any]:
    row = store.fetch_code("lab_jobs", "lab job", code)
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    return {**row, **_verdict(row, moment)}


def job_verdict(store: Store, code: str, as_of: str | None = None) -> dict[str, Any]:
    job = get_job(store, code, as_of)
    keys = (
        "code",
        "plant_code",
        "status",
        "priority",
        "parameter",
        "received_at",
        "due_at",
        "reported_at",
        "turnaround_hours",
        "elapsed_hours",
        "remaining_hours",
        "overdue_hours",
        "breach",
        "on_time",
    )
    return {**{key: job[key] for key in keys}, "partial": job["status"] in OPEN_STATUSES}


_STAMP_COLUMN = {
    "in_analysis": "started_at",
    "reported": "reported_at",
    "cancelled": "cancelled_at",
}


def _move(
    store: Store, actor: str | None, code: str, target: str, at: str, analyst: str = ""
) -> dict[str, Any]:
    actor = require_actor(actor)
    moment = specs.parse_datetime(at, _STAMP_COLUMN[target])
    with store.transaction():
        job = store.fetch_code("lab_jobs", "lab job", code)
        specs.require_transition("lab job", TRANSITIONS, str(job["status"]), target)
        received = specs.parse_datetime(str(job["received_at"]), "received_at")
        if moment < received:
            raise invalid(_STAMP_COLUMN[target], "must not precede received_at")
        if target == "reported" and job["started_at"]:
            started = specs.parse_datetime(str(job["started_at"]), "started_at")
            if moment < started:
                raise invalid("reported_at", "must not precede started_at")
        column = _STAMP_COLUMN[target]
        if target == "in_analysis":
            store.execute(
                f"UPDATE lab_jobs SET status = ?, {column} = ?, analyst = ? WHERE code = ?",
                (target, specs.format_datetime(moment), analyst, job["code"]),
            )
        else:
            store.execute(
                f"UPDATE lab_jobs SET status = ?, {column} = ? WHERE code = ?",
                (target, specs.format_datetime(moment), job["code"]),
            )
        store.audit(actor, target, "lab_job", str(job["code"]), analyst or target)
    return get_job(store, str(job["code"]), at)


def start_job(
    store: Store, actor: str | None, code: str, started_at: str, analyst: str
) -> dict[str, Any]:
    """Start analysis; a named analyst owns the job from here."""
    analyst = specs.require_text(analyst, "analyst")
    return _move(store, actor, code, "in_analysis", started_at, analyst)


def report_job(store: Store, actor: str | None, code: str, reported_at: str) -> dict[str, Any]:
    """Report a result; only a job in analysis can be reported."""
    return _move(store, actor, code, "reported", reported_at)


def cancel_job(store: Store, actor: str | None, code: str, cancelled_at: str) -> dict[str, Any]:
    """Cancel an open job; reported jobs are final and cannot cancel."""
    return _move(store, actor, code, "cancelled", cancelled_at)


def list_jobs(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    parameter: str | None = None,
    as_of: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    state = specs.optional_choice(status, specs.LAB_JOB_STATUSES, "status")
    level = specs.optional_choice(priority, specs.LAB_SLA_PRIORITIES, "priority")
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    rows = store.query_all(
        "SELECT * FROM lab_jobs WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?) AND (? IS NULL OR priority = ?)"
        " AND (? IS NULL OR parameter = ?) ORDER BY due_at, code",
        (plant, plant, state, state, level, level, param, param),
    )
    return [{**row, **_verdict(row, moment)} for row in rows]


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
    return {
        "plant_code": plant["code"],
        "jobs": int(row.get("jobs") or 0),
        "reported": reported,
        "cancelled": int(row.get("cancelled") or 0),
        "open_jobs": int(row.get("open_jobs") or 0),
        "on_time": on_time,
        "breaches": int(row.get("breaches") or 0),
        "on_time_pct": ranking.pct(on_time, reported),
        "mean_turnaround_hours": round(float(row["mean_hours"]), 2)
        if row.get("mean_hours") is not None
        else None,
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
