"""Tanker scheduling for sludge out and chemical deliveries in.

A tanker is a finite daily resource: the jobs booked against it on
one day may not exceed its carrying capacity, and two jobs may not
claim overlapping time windows. Sludge jobs reference the batch they
move and chemical jobs the chemical they deliver, so the schedule
stays tied to the ledgers it serves instead of floating free.
"""

from __future__ import annotations

import re
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

_WINDOW_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

_JOB_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("confirmed", "cancelled"),
    "confirmed": ("in_progress", "cancelled"),
    "in_progress": ("completed", "cancelled"),
    "completed": (),
    "cancelled": (),
}

_ACTIVE_JOB_STATUSES = ("planned", "confirmed", "in_progress")


def _require_window(value: str, field: str) -> str:
    text = value.strip()
    if not _WINDOW_RE.match(text):
        raise invalid(field, "must be a 24-hour HH:MM time")
    return text


def create_tanker(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    capacity_m3: float,
    *,
    compartment_count: int = 1,
    home_plant_code: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    capacity = specs.require_positive(capacity_m3, "capacity_m3")
    if isinstance(compartment_count, bool) or not 1 <= compartment_count <= 8:
        raise invalid("compartment_count", "must be between 1 and 8")
    with store.transaction():
        home = plants.get_plant(store, home_plant_code)["code"] if home_plant_code else None
        if store.exists("tankers", code):
            raise duplicate("tanker", code)
        store.execute(
            "INSERT INTO tankers (code, name, capacity_m3, compartment_count, status,"
            " home_plant_code, created_at) VALUES (?, ?, ?, ?, 'available', ?, ?)",
            (code, name, capacity, compartment_count, home, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "tanker", code, f"capacity_m3={capacity}")
    return get_tanker(store, code)


def get_tanker(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("tankers", "tanker", code)


def list_tankers(store: Store, status: str | None = None) -> list[dict[str, Any]]:
    checked = specs.optional_choice(status, specs.TANKER_STATUSES, "status")
    return store.list_rows("tankers", "code", {"status": checked})


def set_tanker_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    checked = specs.require_choice(status, specs.TANKER_STATUSES, "status")
    with store.transaction():
        tanker = get_tanker(store, code)
        if checked != "available":
            open_jobs = store.query_one_required(
                "SELECT COUNT(*) AS n FROM tanker_jobs WHERE tanker_code = ?"
                " AND status IN ('planned', 'confirmed', 'in_progress')",
                (tanker["code"],),
            )
            if int(open_jobs["n"]):
                raise conflict(
                    f"tanker {tanker['code']} has {open_jobs['n']} open jobs;"
                    " cancel or complete them first"
                )
        store.execute("UPDATE tankers SET status = ? WHERE code = ?", (checked, tanker["code"]))
        store.audit(actor, "status", "tanker", str(tanker["code"]), checked)
    return get_tanker(store, code)


def _check_day_capacity(
    store: Store, tanker: dict[str, Any], scheduled_on: str, volume_m3: float
) -> None:
    booked = store.query_one_required(
        "SELECT COALESCE(SUM(volume_m3), 0) AS total, COUNT(*) AS jobs FROM tanker_jobs"
        " WHERE tanker_code = ? AND scheduled_on = ?"
        " AND status IN ('planned', 'confirmed', 'in_progress')",
        (tanker["code"], scheduled_on),
    )
    capacity = float(tanker["capacity_m3"])
    if float(booked["total"]) + volume_m3 > capacity:
        raise conflict(
            f"tanker {tanker['code']} is booked for {float(booked['total']):g} of"
            f" {capacity:g} m3 on {scheduled_on}; {volume_m3:g} m3 does not fit"
        )


def _check_window_free(
    store: Store, tanker_code: str, scheduled_on: str, start: str, end: str
) -> None:
    clash = store.query_one(
        "SELECT code, window_start, window_end FROM tanker_jobs"
        " WHERE tanker_code = ? AND scheduled_on = ?"
        " AND status IN ('planned', 'confirmed', 'in_progress')"
        " AND window_start < ? AND ? < window_end ORDER BY window_start LIMIT 1",
        (tanker_code, scheduled_on, end, start),
    )
    if clash is not None:
        raise conflict(
            f"window {start}-{end} overlaps job {clash['code']}"
            f" ({clash['window_start']}-{clash['window_end']}) on {scheduled_on}"
        )


def schedule_job(
    store: Store,
    actor: str | None,
    code: str,
    tanker_code: str,
    plant_code: str,
    kind: str,
    scheduled_on: str,
    volume_m3: float,
    *,
    window_start: str = "08:00",
    window_end: str = "16:00",
    sludge_batch_code: str | None = None,
    chemical_code: str | None = None,
    destination: str = "",
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.TANKER_JOB_KINDS, "kind")
    day = specs.parse_date(scheduled_on, "scheduled_on").isoformat()
    volume = specs.require_positive(volume_m3, "volume_m3")
    start = _require_window(window_start, "window_start")
    end = _require_window(window_end, "window_end")
    if end <= start:
        raise invalid("window_end", "must be after window_start")
    if kind == "sludge_out" and not sludge_batch_code:
        raise invalid("sludge_batch", "a sludge_out job must name its batch")
    if kind == "chemical_in" and not chemical_code:
        raise invalid("chemical", "a chemical_in job must name its chemical")
    with store.transaction():
        tanker = get_tanker(store, tanker_code)
        if tanker["status"] != "available":
            raise conflict(f"tanker {tanker['code']} is {tanker['status']}, not available")
        plant = plants.get_plant(store, plant_code)
        batch = (
            store.fetch_code("sludge_batches", "sludge batch", sludge_batch_code)["code"]
            if sludge_batch_code
            else None
        )
        chemical = (
            store.fetch_code("chemicals", "chemical", chemical_code)["code"]
            if chemical_code
            else None
        )
        if store.exists("tanker_jobs", code):
            raise duplicate("tanker job", code)
        _check_day_capacity(store, tanker, day, volume)
        _check_window_free(store, str(tanker["code"]), day, start, end)
        store.execute(
            "INSERT INTO tanker_jobs (code, tanker_code, plant_code, kind, scheduled_on,"
            " window_start, window_end, volume_m3, sludge_batch_code, chemical_code,"
            " destination, status, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)",
            (
                code,
                tanker["code"],
                plant["code"],
                kind,
                day,
                start,
                end,
                volume,
                batch,
                chemical,
                destination.strip(),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "schedule", "tanker_job", code, f"{kind} {volume:g} m3 on {day}")
    return get_job(store, code)


def get_job(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("tanker_jobs", "tanker job", code)


def list_jobs(
    store: Store,
    tanker_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
    on_date: str | None = None,
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "tanker_code", tanker_code, "tanker", status, specs.TANKER_JOB_STATUSES
    )
    filters["plant_code"] = specs.optional_code(plant_code, "plant")
    filters["scheduled_on"] = specs.parse_date(on_date, "on_date").isoformat() if on_date else None
    return store.list_rows("tanker_jobs", "scheduled_on, window_start, code", filters)


def transition_job(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    actual_volume_m3: float | None = None,
    completed_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.TANKER_JOB_STATUSES, "status")
    with store.transaction():
        job = get_job(store, code)
        specs.require_transition("tanker job", _JOB_TRANSITIONS, str(job["status"]), target)
        actual = job["actual_volume_m3"]
        done_on = job["completed_on"]
        if target == "completed":
            if actual_volume_m3 is None:
                raise invalid("actual_volume_m3", "completion must record the volume moved")
            actual = specs.require_non_negative(actual_volume_m3, "actual_volume_m3")
            tanker = get_tanker(store, str(job["tanker_code"]))
            if actual > float(tanker["capacity_m3"]):
                raise invalid("actual_volume_m3", "exceeds the tanker's capacity")
            done_on = (
                specs.parse_date(completed_on, "completed_on").isoformat()
                if completed_on
                else str(job["scheduled_on"])
            )
        store.execute(
            "UPDATE tanker_jobs SET status = ?, actual_volume_m3 = ?, completed_on = ?"
            " WHERE code = ?",
            (target, actual, done_on, job["code"]),
        )
        store.audit(actor, "transition", "tanker_job", str(job["code"]), target)
    return get_job(store, code)


def day_plan(store: Store, on_date: str) -> dict[str, Any]:
    """Every tanker's booked load for one day, with headroom left."""
    day = specs.parse_date(on_date, "on_date").isoformat()
    rows = store.query_all(
        "SELECT t.code AS tanker_code, t.name, t.capacity_m3, t.status,"
        " COUNT(j.code) AS jobs,"
        " COALESCE(SUM(CASE WHEN j.status IN ('planned', 'confirmed', 'in_progress')"
        "   THEN j.volume_m3 END), 0) AS booked_m3,"
        " COALESCE(SUM(CASE WHEN j.status = 'completed'"
        "   THEN j.actual_volume_m3 END), 0) AS moved_m3"
        " FROM tankers t LEFT JOIN tanker_jobs j"
        "   ON j.tanker_code = t.code AND j.scheduled_on = ?"
        " GROUP BY t.code ORDER BY t.code",
        (day,),
    )
    jobs_by_tanker: dict[str, list[dict[str, Any]]] = {}
    for job in list_jobs(store, on_date=day):
        jobs_by_tanker.setdefault(str(job["tanker_code"]), []).append(job)
    tankers = []
    for row in rows:
        capacity = float(row["capacity_m3"])
        booked = float(row["booked_m3"])
        tankers.append(
            {
                **row,
                "booked_m3": round(booked, 3),
                "moved_m3": round(float(row["moved_m3"]), 3),
                "headroom_m3": round(capacity - booked, 3),
                "utilisation_pct": round(100.0 * booked / capacity, 1) if capacity else None,
                "jobs_detail": jobs_by_tanker.get(str(row["tanker_code"]), []),
            }
        )
    return {
        "on_date": day,
        "tankers": tankers,
        "total_booked_m3": round(sum(float(t["booked_m3"]) for t in tankers), 3),
        "total_capacity_m3": round(sum(float(t["capacity_m3"]) for t in tankers), 3),
        "partial": not tankers,
    }


def tanker_summary(
    store: Store, since: str | None = None, until: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Volumes moved by kind, completion rate and overdue planned jobs."""
    reference = specs.as_of_day(as_of).isoformat()
    by_kind = store.query_all(
        "SELECT kind, COUNT(*) AS jobs,"
        " COALESCE(SUM(volume_m3), 0) AS planned_m3,"
        " COALESCE(SUM(actual_volume_m3), 0) AS moved_m3"
        " FROM tanker_jobs WHERE status != 'cancelled'"
        " AND (? IS NULL OR scheduled_on >= ?) AND (? IS NULL OR scheduled_on <= ?)"
        " GROUP BY kind ORDER BY kind",
        specs.optional_date_range(since, until),
    )
    counts = store.query_one_required(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed,"
        " SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled,"
        " SUM(CASE WHEN status IN ('planned', 'confirmed') AND scheduled_on < ?"
        "   THEN 1 ELSE 0 END) AS overdue"
        " FROM tanker_jobs",
        (reference,),
    )
    overdue_jobs = store.query_all(
        "SELECT code, tanker_code, plant_code, kind, scheduled_on, volume_m3, status"
        " FROM tanker_jobs WHERE status IN ('planned', 'confirmed') AND scheduled_on < ?"
        " ORDER BY scheduled_on, code",
        (reference,),
    )
    total = int(counts["total"] or 0)
    completed = int(counts["completed"] or 0)
    decided = completed + int(counts["cancelled"] or 0)
    return {
        "since": since,
        "until": until,
        "as_of": reference,
        "by_kind": [
            {
                **row,
                "planned_m3": round(float(row["planned_m3"]), 3),
                "moved_m3": round(float(row["moved_m3"]), 3),
            }
            for row in by_kind
        ],
        "jobs": total,
        "completed": completed,
        "cancelled": int(counts["cancelled"] or 0),
        "completion_rate_pct": round(100.0 * completed / decided, 1) if decided else None,
        "overdue": int(counts["overdue"] or 0),
        "overdue_jobs": overdue_jobs,
        "partial": total == 0,
    }
