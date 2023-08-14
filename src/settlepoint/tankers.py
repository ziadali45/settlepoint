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
