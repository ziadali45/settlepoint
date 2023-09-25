"""Confined-space entry permits with atmosphere checks.

Wet wells, tanks and chambers kill quickly when the atmosphere is
wrong. A permit cannot issue without a named attendant, a rescue
plan, and gas readings inside stated limits — oxygen 19.5-23.5%,
hydrogen sulphide below 10 ppm, flammable gas below 10% of the
lower explosive limit — and it expires within a single shift so
yesterday's readings never authorise today's entry.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

OXYGEN_MIN_PCT = 19.5
OXYGEN_MAX_PCT = 23.5
H2S_MAX_PPM = 10.0
LEL_MAX_PCT = 10.0
MAX_VALIDITY_HOURS = 12.0


def atmosphere_problems(oxygen_pct: float, h2s_ppm: float, lel_pct: float) -> list[str]:
    problems = []
    if oxygen_pct < OXYGEN_MIN_PCT:
        problems.append(f"oxygen {oxygen_pct:g}% is below {OXYGEN_MIN_PCT:g}%")
    if oxygen_pct > OXYGEN_MAX_PCT:
        problems.append(f"oxygen {oxygen_pct:g}% exceeds {OXYGEN_MAX_PCT:g}%")
    if h2s_ppm >= H2S_MAX_PPM:
        problems.append(f"hydrogen sulphide {h2s_ppm:g} ppm is not below {H2S_MAX_PPM:g} ppm")
    if lel_pct >= LEL_MAX_PCT:
        problems.append(f"flammable gas {lel_pct:g}% LEL is not below {LEL_MAX_PCT:g}% LEL")
    return problems


def issue_permit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    location: str,
    work: str,
    entrants: int,
    attendant: str,
    rescue_plan: str,
    oxygen_pct: float,
    h2s_ppm: float,
    lel_pct: float,
    valid_from: str,
    valid_until: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    location = specs.require_text(location, "location")
    work = specs.require_text(work, "work")
    attendant = specs.require_text(attendant, "attendant")
    rescue_plan = specs.require_text(rescue_plan, "rescue_plan")
    if isinstance(entrants, bool) or not isinstance(entrants, int) or entrants < 1:
        raise invalid("entrants", "must be at least 1")
    for value, field in ((oxygen_pct, "oxygen_pct"), (h2s_ppm, "h2s_ppm"), (lel_pct, "lel_pct")):
        specs.require_non_negative(value, field)
    problems = atmosphere_problems(oxygen_pct, h2s_ppm, lel_pct)
    if problems:
        raise conflict("unsafe atmosphere: " + "; ".join(problems))
    start = specs.parse_datetime(valid_from, "valid_from")
    end = specs.parse_datetime(valid_until, "valid_until")
    if end <= start:
        raise invalid("valid_until", "must be after valid_from")
    if end - start > timedelta(hours=MAX_VALIDITY_HOURS):
        raise invalid("valid_until", f"a permit may span at most {MAX_VALIDITY_HOURS:g} hours")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("entry_permits", code):
            raise duplicate("entry permit", code)
        store.execute(
            "INSERT INTO entry_permits (code, plant_code, location, work, entrants,"
            " attendant, rescue_plan, oxygen_pct, h2s_ppm, lel_pct, valid_from,"
            " valid_until, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?)",
            (
                code,
                plant["code"],
                location,
                work,
                entrants,
                attendant,
                rescue_plan,
                oxygen_pct,
                h2s_ppm,
                lel_pct,
                specs.format_datetime(start),
                specs.format_datetime(end),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "issue", "entry_permit", code, f"{location}: {work}")
    return get_permit(store, code)


def get_permit(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("entry_permits", "entry permit", code)


def list_permits(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_rows(
        "entry_permits",
        "valid_from DESC, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, specs.ENTRY_PERMIT_STATUSES, "status"),
        },
    )


def close_permit(
    store: Store,
    actor: str | None,
    code: str,
    *,
    closed_at: str | None = None,
    note: str = "",
    cancelled: bool = False,
) -> dict[str, Any]:
    actor = require_actor(actor)
    moment = specs.parse_datetime(closed_at, "closed_at") if closed_at else specs.now_utc()
    with store.transaction():
        permit = get_permit(store, code)
        if permit["status"] != "issued":
            raise conflict(f"entry permit {permit['code']} is already {permit['status']}")
        status = "cancelled" if cancelled else "closed"
        store.execute(
            "UPDATE entry_permits SET status = ?, closed_at = ?, close_note = ? WHERE code = ?",
            (status, specs.format_datetime(moment), note.strip(), permit["code"]),
        )
        store.audit(actor, status, "entry_permit", str(permit["code"]), note.strip())
    return get_permit(store, code)


def permit_board(
    store: Store, plant_code: str | None = None, at: str | None = None
) -> dict[str, Any]:
    """Issued permits split into live now and expired unclosed."""
    moment = specs.parse_datetime(at, "at") if at else specs.now_utc()
    issued = list_permits(store, plant_code, "issued")
    live = []
    expired = []
    for permit in issued:
        start = specs.parse_datetime(str(permit["valid_from"]), "valid_from")
        end = specs.parse_datetime(str(permit["valid_until"]), "valid_until")
        entry = {**permit, "hours_remaining": round((end - moment).total_seconds() / 3600.0, 2)}
        if start <= moment < end:
            live.append(entry)
        elif moment >= end:
            expired.append(entry)
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "at": specs.format_datetime(moment),
        "live": live,
        "expired_unclosed": expired,
        "live_entrants": sum(int(p["entrants"]) for p in live),
        "partial": not issued,
    }
