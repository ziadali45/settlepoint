"""Tanker register and fleet summary.

Job scheduling against daily capacity and time windows lives in
``tanker_jobs``; this module owns the tanker register itself and
the fleet-wide summary of volumes moved, completion rate and
overdue planned jobs.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor
from settlepoint.tanker_jobs import day_plan as day_plan
from settlepoint.tanker_jobs import get_job as get_job
from settlepoint.tanker_jobs import list_jobs as list_jobs
from settlepoint.tanker_jobs import schedule_job as schedule_job
from settlepoint.tanker_jobs import transition_job as transition_job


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
