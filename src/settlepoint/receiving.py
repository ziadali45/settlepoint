"""Receiving-water quality monitoring around an outfall.

Upstream sites set the background, downstream sites show what the discharge
added. Sites carry dated parameter limits (maximum for pollutants, minimum
for dissolved oxygen); readings are judged against the limit in force on
the sampled day. Distance is signed metres from the outfall, negative upstream.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

SITE_STATUSES = ("active", "inactive")
LIMIT_DIRECTIONS = ("max", "min")
TRANSITIONS: dict[str, tuple[str, ...]] = {"active": ("inactive",), "inactive": ("active",)}


def _position(distance_m: float) -> str:
    return "upstream" if distance_m < 0 else "downstream" if distance_m > 0 else "at_outfall"


def _check_ph(parameter: str, value: float, field: str) -> None:
    if parameter == "ph" and value > 14.0:
        raise invalid(field, "pH must be between 0 and 14")


_INSERT_COLUMNS: dict[str, tuple[str, ...]] = {
    "receiving_limits": (
        "code",
        "site_code",
        "parameter",
        "limit_value",
        "direction",
        "effective_from",
    ),
    "receiving_readings": (
        "code",
        "site_code",
        "sampled_at",
        "parameter",
        "value",
        "unit",
        "method",
    ),
}


def _insert(store: Store, table: str, values: tuple[Any, ...]) -> None:
    """Insert one row; identifiers come only from the allowlist above."""
    columns = _INSERT_COLUMNS[table]
    if len(values) != len(columns):
        raise invalid(table, "value count does not match the insert columns")
    marks = ", ".join("?" for _ in values)
    now = specs.format_datetime(specs.now_utc())
    store.execute(
        f"INSERT INTO {table} ({', '.join(columns)}, created_at) VALUES ({marks}, ?)",
        (*values, now),
    )


def create_site(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    watercourse: str,
    distance_downstream_m: float,
) -> dict[str, Any]:
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        entities.Registry("receiving_sites", "receiving site", "receiving_site"),
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "watercourse": specs.require_text(watercourse, "watercourse"),
            "distance_downstream_m": specs.require_finite(
                distance_downstream_m, "distance_downstream_m"
            ),
            "status": "active",
        },
        get_site,
    )


def get_site(store: Store, code: str) -> dict[str, Any]:
    site = store.fetch_code("receiving_sites", "receiving site", code)
    stats = store.query_one(
        "SELECT COUNT(*) AS n, MAX(sampled_at) AS latest FROM receiving_readings"
        " WHERE site_code = ?",
        (site["code"],),
    )
    return dict(
        site,
        position=_position(float(site["distance_downstream_m"])),
        readings=int(stats["n"]) if stats else 0,
        latest_sampled_at=stats["latest"] if stats else None,
    )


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


set_status = entities.status_setter(
    entities.Registry("receiving_sites", "receiving site", "receiving_site"),
    TRANSITIONS,
    SITE_STATUSES,
    get_site,
)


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
    actor, code = require_actor(actor), specs.require_code(code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    direction = specs.require_choice(direction, LIMIT_DIRECTIONS, "direction")
    limit_value = specs.require_non_negative(limit_value, "limit_value")
    _check_ph(parameter, limit_value, "limit_value")
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    with store.transaction():
        site = store.fetch_code("receiving_sites", "receiving site", site_code)
        if store.exists("receiving_limits", code):
            raise duplicate("receiving limit", code)
        _insert(
            store, "receiving_limits", (code, site["code"], parameter, limit_value, direction, day)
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
        " AND (? IS NULL OR parameter = ?) ORDER BY effective_from, code",
        (site, site, param, param),
    )


def _limit_in_force(
    limits: list[dict[str, Any]], parameter: str, sampled_at: str
) -> dict[str, Any] | None:
    day = sampled_at[:10]
    applicable = [
        x for x in limits if x["parameter"] == parameter and str(x["effective_from"]) <= day
    ]
    return applicable[-1] if applicable else None


def _verdict(row: dict[str, Any], limit: dict[str, Any] | None) -> dict[str, Any]:
    value = float(row["value"])
    bound = float(limit["limit_value"]) if limit else None
    problems = (
        ["above_limit"]
        if limit and limit["direction"] == "max" and bound is not None and value > bound
        else ["below_limit"]
        if limit and limit["direction"] == "min" and bound is not None and value < bound
        else []
    )
    return {
        "limit_code": limit["code"] if limit else None,
        "limit_value": float(limit["limit_value"]) if limit else None,
        "direction": limit["direction"] if limit else None,
        "exceedance": bool(problems),
        **entity_readings.verdict_fields(problems),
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
    actor, code = require_actor(actor), specs.require_code(code)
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
        _insert(
            store,
            "receiving_readings",
            (code, site["code"], sampled, parameter, value, unit, method),
        )
        store.audit(actor, "record", "receiving_site", str(site["code"]), code)
        limits = list_limits(store, str(site["code"]))
    keys = ("code", "site_code", "sampled_at", "parameter", "value", "unit", "method")
    row = dict(
        zip(keys, (code, site["code"], sampled, parameter, value, unit, method), strict=True)
    )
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
