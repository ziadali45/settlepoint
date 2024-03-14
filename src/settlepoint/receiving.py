"""Receiving-water quality monitoring around an outfall.

Effluent compliance at the pipe does not prove the river is
unharmed: sites upstream of the discharge set the background,
sites downstream show what the discharge added. Each site
carries dated parameter limits (a maximum for pollutants, a
minimum for dissolved oxygen), readings are judged against the
limit in force on the sampled day, and the upstream/downstream
comparison separates the plant's impact from what already
arrived from above. Distance is signed metres from the outfall,
negative upstream.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

SITE_STATUSES = ("active", "inactive")
LIMIT_DIRECTIONS = ("max", "min")
TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("inactive",), "inactive": ("active",)}
# Parameters where a downstream fall, not a rise, is deterioration.
LOWER_IS_WORSE = ("dissolved_oxygen",)


def _position(distance_m: float) -> str:
    if distance_m < 0:
        return "upstream"
    if distance_m > 0:
        return "downstream"
    return "at_outfall"


def _check_ph(parameter: str, value: float, field: str) -> None:
    if parameter == "ph" and value > 14.0:
        raise invalid(field, "pH must be between 0 and 14")


def create_site(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    watercourse: str,
    distance_downstream_m: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    watercourse = specs.require_text(watercourse, "watercourse")
    if not math.isfinite(distance_downstream_m):
        raise invalid("distance_downstream_m", "must be a finite number")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("receiving_sites", code):
            raise duplicate("receiving site", code)
        store.execute(
            "INSERT INTO receiving_sites (code, plant_code, name, watercourse,"
            " distance_downstream_m, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                name,
                watercourse,
                distance_downstream_m,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "receiving_site", code, str(plant["code"]))
    return get_site(store, code)


def get_site(store: Store, code: str) -> dict[str, Any]:
    site = store.fetch_code("receiving_sites", "receiving site", code)
    stats = store.query_one(
        "SELECT COUNT(*) AS readings, MAX(sampled_at) AS latest_sampled_at"
        " FROM receiving_readings WHERE site_code = ?",
        (site["code"],),
    )
    return {
        **site,
        "position": _position(float(site["distance_downstream_m"])),
        "readings": int(stats["readings"]) if stats else 0,
        "latest_sampled_at": stats["latest_sampled_at"] if stats else None,
    }


def list_sites(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "receiving_sites",
        "plant_code, distance_downstream_m, code",
        plant_code,
        status,
        SITE_STATUSES,
    )
    return [get_site(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, SITE_STATUSES, "status")
    with store.transaction():
        site = store.fetch_code("receiving_sites", "receiving site", code)
        specs.require_transition("receiving site", TRANSITIONS, str(site["status"]), target)
        store.execute(
            "UPDATE receiving_sites SET status = ? WHERE code = ?", (target, site["code"])
        )
        store.audit(actor, "status", "receiving_site", str(site["code"]), target)
    return get_site(store, str(site["code"]))


def set_limit(
    store: Store,
    actor: str | None,
    code: str,
    site_code: str,
    parameter: str,
    limit_value: float,
    direction: str,
    effective_from: str,
) -> dict[str, Any]:
    """Record the limit for one parameter in force from a date."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    direction = specs.require_choice(direction, LIMIT_DIRECTIONS, "direction")
    limit_value = specs.require_non_negative(limit_value, "limit_value")
    _check_ph(parameter, limit_value, "limit_value")
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    with store.transaction():
        site = store.fetch_code("receiving_sites", "receiving site", site_code)
        if store.exists("receiving_limits", code):
            raise duplicate("receiving limit", code)
        store.execute(
            "INSERT INTO receiving_limits (code, site_code, parameter, limit_value,"
            " direction, effective_from, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                site["code"],
                parameter,
                limit_value,
                direction,
                day,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "receiving_limit", code, str(site["code"]))
    return store.fetch_code("receiving_limits", "receiving limit", code)


def list_limits(
    store: Store, site_code: str | None = None, parameter: str | None = None
) -> list[dict[str, Any]]:
    site = specs.optional_code(site_code, "site")
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    return store.query_all(
        "SELECT * FROM receiving_limits WHERE (? IS NULL OR site_code = ?)"
        " AND (? IS NULL OR parameter = ?)"
        " ORDER BY site_code, parameter, effective_from, code",
        (site, site, param, param),
    )


def _limit_in_force(
    limits: list[dict[str, Any]], parameter: str, sampled_at: str
) -> dict[str, Any] | None:
    """Latest limit for the parameter effective on or before sampling."""
    day = sampled_at[:10]
    applicable = [
        limit
        for limit in limits
        if limit["parameter"] == parameter and str(limit["effective_from"]) <= day
    ]
    return applicable[-1] if applicable else None


def _verdict(row: dict[str, Any], limit: dict[str, Any] | None) -> dict[str, Any]:
    value = float(row["value"])
    problems: list[str] = []
    if limit is not None:
        bound = float(limit["limit_value"])
        if limit["direction"] == "max" and value > bound:
            problems.append("above_limit")
        if limit["direction"] == "min" and value < bound:
            problems.append("below_limit")
    return {
        "limit_code": limit["code"] if limit else None,
        "limit_value": float(limit["limit_value"]) if limit else None,
        "direction": limit["direction"] if limit else None,
        "exceedance": bool(problems),
        "problems": problems,
        "compliant": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    code: str,
    site_code: str,
    sampled_at: str,
    parameter: str,
    value: float,
    unit: str,
    *,
    method: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    value = specs.require_non_negative(value, "value")
    _check_ph(parameter, value, "value")
    sampled = specs.format_datetime(specs.parse_datetime(sampled_at, "sampled_at"))
    method = method.strip()
    if len(method) > 200:
        raise invalid("method", "must be at most 200 characters")
    with store.transaction():
        site = store.fetch_code("receiving_sites", "receiving site", site_code)
        if site["status"] != "active":
            raise conflict("an inactive receiving site cannot record readings")
        if store.exists("receiving_readings", code):
            raise duplicate("receiving reading", code)
        store.execute(
            "INSERT INTO receiving_readings (code, site_code, sampled_at, parameter,"
            " value, unit, method, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                site["code"],
                sampled,
                parameter,
                value,
                unit,
                method,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "receiving_site", str(site["code"]), code)
        limits = list_limits(store, str(site["code"]))
    row = {
        "code": code,
        "site_code": site["code"],
        "sampled_at": sampled,
        "parameter": parameter,
        "value": value,
        "unit": unit,
        "method": method,
    }
    return {**row, **_verdict(row, _limit_in_force(limits, parameter, sampled))}


def list_readings(
    store: Store,
    site_code: str,
    parameter: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    site = store.fetch_code("receiving_sites", "receiving site", site_code)
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    rows = store.query_all(
        "SELECT * FROM receiving_readings WHERE site_code = ?"
        " AND (? IS NULL OR parameter = ?)"
        " AND (? IS NULL OR sampled_at >= ?) AND (? IS NULL OR sampled_at <= ?)"
        " ORDER BY sampled_at DESC, code DESC",
        (site["code"], param, param, *specs.optional_datetime_range(since, until)),
    )
    limits = list_limits(store, str(site["code"]))
    return [
        {
            **row,
            **_verdict(row, _limit_in_force(limits, str(row["parameter"]), str(row["sampled_at"]))),
        }
        for row in rows
    ]
