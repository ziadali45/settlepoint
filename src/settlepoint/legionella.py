"""Legionella control: little-used outlets and flushing discipline.

Stagnant warm water in little-used outlets is where legionella
grows. Each outlet carries a flushing interval; a flush records
the outlet temperature, judged against the stated control band —
cold at or below 20 C, hot at or above 50 C, with the growth range
between flagged. The summary names outlets overdue for flushing
and those last measured inside the growth range.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

COLD_MAX_C = 20.0
HOT_MIN_C = 50.0


def temperature_verdict(temperature_c: float | None) -> str | None:
    if temperature_c is None:
        return None
    if temperature_c <= COLD_MAX_C:
        return "cold_controlled"
    if temperature_c >= HOT_MIN_C:
        return "hot_controlled"
    return "growth_range"


def create_outlet(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    location: str,
    kind: str,
    *,
    flush_interval_days: int = 7,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    location = specs.require_text(location, "location")
    kind = specs.require_choice(kind, specs.OUTLET_KINDS, "kind")
    if (
        isinstance(flush_interval_days, bool)
        or not isinstance(flush_interval_days, int)
        or flush_interval_days < 1
    ):
        raise invalid("flush_interval_days", "must be a positive whole number")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("water_outlets", code):
            raise duplicate("water outlet", code)
        store.execute(
            "INSERT INTO water_outlets (code, plant_code, location, kind,"
            " flush_interval_days, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                location,
                kind,
                flush_interval_days,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "water_outlet", code, location)
    return get_outlet(store, code)


def get_outlet(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("water_outlets", "water outlet", code)


def list_outlets(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_rows(
        "water_outlets",
        "plant_code, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, specs.OUTLET_STATUSES, "status"),
        },
    )


def record_flush(
    store: Store,
    actor: str | None,
    code: str,
    outlet_code: str,
    flushed_on: str,
    *,
    temperature_c: float | None = None,
    flushed_by: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(flushed_on, "flushed_on").isoformat()
    if temperature_c is not None and not 0 <= temperature_c <= 100:
        raise invalid("temperature_c", "must be between 0 and 100")
    with store.transaction():
        outlet = get_outlet(store, outlet_code)
        if outlet["status"] != "active":
            raise conflict(f"outlet {outlet['code']} is {outlet['status']}")
        if store.exists("outlet_flushes", code):
            raise duplicate("outlet flush", code)
        store.execute(
            "INSERT INTO outlet_flushes (code, outlet_code, flushed_on,"
            " temperature_c, flushed_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                code,
                outlet["code"],
                day,
                temperature_c,
                flushed_by.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "flush", "water_outlet", str(outlet["code"]), day)
    row = store.fetch_code("outlet_flushes", "outlet flush", code)
    return {**row, "temperature_verdict": temperature_verdict(temperature_c)}


def legionella_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Flushing currency and growth-range temperatures per outlet."""
    reference = specs.as_of_day(as_of)
    outlets = list_outlets(store, plant_code, "active")
    entries = []
    for outlet in outlets:
        latest = store.query_one(
            "SELECT flushed_on, temperature_c FROM outlet_flushes"
            " WHERE outlet_code = ? ORDER BY flushed_on DESC, code DESC LIMIT 1",
            (outlet["code"],),
        )
        if latest is None:
            entries.append(
                {
                    **outlet,
                    "last_flushed_on": None,
                    "days_since_flush": None,
                    "overdue": True,
                    "temperature_verdict": None,
                }
            )
            continue
        days_since = (reference - specs.parse_date(str(latest["flushed_on"]), "flushed_on")).days
        temperature = (
            float(latest["temperature_c"]) if latest["temperature_c"] is not None else None
        )
        entries.append(
            {
                **outlet,
                "last_flushed_on": latest["flushed_on"],
                "days_since_flush": days_since,
                "overdue": days_since > int(outlet["flush_interval_days"]),
                "last_temperature_c": temperature,
                "temperature_verdict": temperature_verdict(temperature),
            }
        )
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "as_of": reference.isoformat(),
        "outlets": entries,
        "overdue": [e["code"] for e in entries if e["overdue"]],
        "growth_range": [e["code"] for e in entries if e["temperature_verdict"] == "growth_range"],
        "partial": not entries,
    }
