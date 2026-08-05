"""Tanker jobs: scheduling against daily capacity and time windows.

A tanker is a finite daily resource: the jobs booked against it on
one day may not exceed its carrying capacity, and two jobs may not
claim overlapping time windows. Sludge jobs reference the batch they
move and chemical jobs the chemical they deliver, so the schedule
stays tied to the ledgers it serves instead of floating free. The
tanker register and fleet summary stay in ``tankers``.
"""

from __future__ import annotations

import re
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store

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
