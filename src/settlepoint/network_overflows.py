"""Overflow (CSO) events: untreated discharges from the sewer network.

An event is open until contained, and closed only with the time it
stopped: duration and estimated volume are the numbers regulators ask
for, so neither is allowed to stay vague once an event is closed.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, invalid_transition
from settlepoint.network import get_catchment
from settlepoint.network_assets import get_manhole
from settlepoint.store import Store, require_actor

_OVERFLOW_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("contained", "closed"),
    "contained": ("closed",),
    "closed": (),
}


def _with_duration(row: dict[str, Any]) -> dict[str, Any]:
    if row["ended_at"]:
        started = specs.parse_datetime(str(row["started_at"]), "started_at")
        ended = specs.parse_datetime(str(row["ended_at"]), "ended_at")
        row["duration_hours"] = round((ended - started).total_seconds() / 3600.0, 3)
    else:
        row["duration_hours"] = None
    return row


def create_overflow(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    started_at: str,
    cause: str,
    estimated_volume_m3: float = 0.0,
    manhole_code: str | None = None,
    receiving_water: str = "",
    ended_at: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    cause = specs.require_choice(cause, specs.OVERFLOW_CAUSES, "cause")
    volume = specs.require_non_negative(estimated_volume_m3, "estimated_volume_m3")
    started = specs.parse_datetime(started_at, "started_at")
    ended = specs.parse_datetime(ended_at, "ended_at") if ended_at else None
    if ended is not None and ended < started:
        raise invalid("ended_at", "must not precede started_at")
    receiving_water = receiving_water.strip()
    if len(receiving_water) > 500:
        raise invalid("receiving_water", "must be at most 500 characters")
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        manhole = get_manhole(store, manhole_code) if manhole_code else None
        if manhole is not None and manhole["catchment_code"] != catchment["code"]:
            raise conflict("manhole belongs to a different catchment")
        if store.exists("overflow_events", code):
            raise duplicate("overflow event", code)
        store.execute(
            "INSERT INTO overflow_events"
            " (code, catchment_code, manhole_code, started_at, ended_at,"
            "  estimated_volume_m3, cause, receiving_water, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                catchment["code"],
                manhole["code"] if manhole else None,
                specs.format_datetime(started),
                specs.format_datetime(ended) if ended else None,
                volume,
                cause,
                receiving_water,
                "closed" if ended else "open",
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor, "create", "overflow_event", code, f"catchment={catchment['code']} cause={cause}"
        )
    return get_overflow(store, code)


def get_overflow(store: Store, code: str) -> dict[str, Any]:
    return _with_duration(store.fetch_code("overflow_events", "overflow event", code))


def list_overflows(
    store: Store,
    catchment_code: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.OVERFLOW_STATUSES, "status")
    catchment = specs.require_code(catchment_code, "catchment") if catchment_code else None
    since_dt = specs.parse_datetime(since, "since") if since else None
    until_dt = specs.parse_datetime(until, "until") if until else None
    if since_dt and until_dt and until_dt < since_dt:
        raise invalid("until", "must not precede since")
    rows = store.query_all(
        "SELECT * FROM overflow_events"
        " WHERE (? IS NULL OR catchment_code = ?) AND (? IS NULL OR status = ?)"
        " AND (? IS NULL OR started_at >= ?) AND (? IS NULL OR started_at <= ?)"
        " ORDER BY started_at DESC, code DESC",
        (
            catchment,
            catchment,
            status,
            status,
            specs.format_datetime(since_dt) if since_dt else None,
            specs.format_datetime(since_dt) if since_dt else None,
            specs.format_datetime(until_dt) if until_dt else None,
            specs.format_datetime(until_dt) if until_dt else None,
        ),
    )
    return [_with_duration(row) for row in rows]


def transition_overflow(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    ended_at: str | None = None,
    estimated_volume_m3: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.OVERFLOW_STATUSES, "status")
    volume = (
        specs.require_non_negative(estimated_volume_m3, "estimated_volume_m3")
        if estimated_volume_m3 is not None
        else None
    )
    with store.transaction():
        event = get_overflow(store, code)
        current = str(event["status"])
        if status not in _OVERFLOW_TRANSITIONS[current]:
            raise invalid_transition("overflow event", current, status)
        ended = event["ended_at"]
        if status == "closed":
            if ended_at is None and ended is None:
                raise invalid("ended_at", "closing an overflow requires its end time")
            if ended_at is not None:
                ended_dt = specs.parse_datetime(ended_at, "ended_at")
                started_dt = specs.parse_datetime(str(event["started_at"]), "started_at")
                if ended_dt < started_dt:
                    raise invalid("ended_at", "must not precede started_at")
                ended = specs.format_datetime(ended_dt)
        store.execute(
            "UPDATE overflow_events SET status = ?, ended_at = ?,"
            " estimated_volume_m3 = COALESCE(?, estimated_volume_m3) WHERE code = ?",
            (status, ended, volume, event["code"]),
        )
        store.audit(actor, "status", "overflow_event", str(event["code"]), f"{current}->{status}")
    return get_overflow(store, code)


def overflow_summary(
    store: Store,
    catchment_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    catchment = specs.require_code(catchment_code, "catchment") if catchment_code else None
    since_dt = specs.parse_datetime(since, "since") if since else None
    until_dt = specs.parse_datetime(until, "until") if until else None
    if since_dt and until_dt and until_dt < since_dt:
        raise invalid("until", "must not precede since")
    params = (
        catchment,
        catchment,
        specs.format_datetime(since_dt) if since_dt else None,
        specs.format_datetime(since_dt) if since_dt else None,
        specs.format_datetime(until_dt) if until_dt else None,
        specs.format_datetime(until_dt) if until_dt else None,
    )
    where = (
        " WHERE (? IS NULL OR catchment_code = ?)"
        " AND (? IS NULL OR started_at >= ?) AND (? IS NULL OR started_at <= ?)"
    )
    totals = store.query_one(
        "SELECT COUNT(*) AS events,"
        " COALESCE(SUM(estimated_volume_m3), 0) AS total_volume_m3,"
        " SUM(CASE WHEN status != 'closed' THEN 1 ELSE 0 END) AS open_events,"
        " COALESCE(AVG(CASE WHEN ended_at IS NOT NULL THEN"
        "   (julianday(ended_at) - julianday(started_at)) * 24.0 END), 0)"
        "   AS mean_duration_hours"
        " FROM overflow_events" + where,
        params,
    )
    assert totals is not None
    by_cause = store.query_all(
        "SELECT cause, COUNT(*) AS events,"
        " COALESCE(SUM(estimated_volume_m3), 0) AS total_volume_m3"
        " FROM overflow_events" + where + " GROUP BY cause ORDER BY cause",
        params,
    )
    return {
        "catchment_code": catchment,
        "events": int(totals["events"]),
        "total_volume_m3": float(totals["total_volume_m3"]),
        "open_events": int(totals["open_events"] or 0),
        "mean_duration_hours": round(float(totals["mean_duration_hours"]), 3),
        "by_cause": by_cause,
    }
