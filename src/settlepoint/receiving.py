"""Receiving-water quality monitoring around an outfall.

Upstream sites set the background, downstream sites show what the discharge
added. Sites carry dated parameter limits (maximum for pollutants, minimum
for dissolved oxygen); readings are judged against the limit in force on
the sampled day. Distance is signed metres from the outfall, negative upstream.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import plants, ranking, specs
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


def _insert(store: Store, table: str, columns: str, values: tuple[Any, ...]) -> None:
    """Insert one row; table/columns come only from literal call sites."""
    marks = ", ".join("?" for _ in values)
    now = specs.format_datetime(specs.now_utc())
    store.execute(
        f"INSERT INTO {table} ({columns}, created_at) VALUES ({marks}, ?)", (*values, now)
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
    actor, code = require_actor(actor), specs.require_code(code)
    name = specs.require_text(name, "name")
    watercourse = specs.require_text(watercourse, "watercourse")
    if not math.isfinite(distance_downstream_m):
        raise invalid("distance_downstream_m", "must be a finite number")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("receiving_sites", code):
            raise duplicate("receiving site", code)
        _insert(
            store,
            "receiving_sites",
            "code, plant_code, name, watercourse, distance_downstream_m, status",
            (code, plant["code"], name, watercourse, distance_downstream_m, "active"),
        )
        store.audit(actor, "create", "receiving_site", code, str(plant["code"]))
    return get_site(store, code)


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
            store,
            "receiving_limits",
            "code, site_code, parameter, limit_value, direction, effective_from",
            (code, site["code"], parameter, limit_value, direction, day),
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
            "code, site_code, sampled_at, parameter, value, unit, method",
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


def _parameter_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = ranking.field_values(rows, "value")
    exceedances = sum(1 for row in rows if row["exceedance"])
    return {
        "readings": len(rows),
        "unit": rows[0]["unit"] if rows else None,
        "mean": ranking.mean(values, 3),
        "exceedances": exceedances,
        "max": round(max(values), 3) if values else None,
        "exceedance_pct": ranking.pct(exceedances, len(rows)),
    }


def _by_parameter(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        name: _parameter_stats([r for r in rows if r["parameter"] == name])
        for name in sorted({str(r["parameter"]) for r in rows})
    }


def site_summary(
    store: Store, site_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Exceedances and mean/max per parameter at one site."""
    site = get_site(store, site_code)
    rows = list_readings(store, str(site["code"]), since=since, until=until)
    exceedances = [str(row["code"]) for row in rows if row["exceedance"]]
    return {
        "site_code": site["code"],
        "plant_code": site["plant_code"],
        "position": site["position"],
        "readings": len(rows),
        "exceedances": len(exceedances),
        "exceedance_codes": exceedances,
        "exceedance_pct": ranking.pct(len(exceedances), len(rows)),
        "parameters": _by_parameter(rows),
        "partial": not rows,
    }


def impact(
    store: Store,
    plant_code: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Paired upstream/downstream means; deterioration is a downstream
    rise (fall for dissolved oxygen, half-unit shift for pH)."""
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    plant = plants.get_plant(store, plant_code)
    sides: dict[str, list[dict[str, Any]]] = {"upstream": [], "downstream": []}
    for site in list_sites(store, str(plant["code"])):
        position = str(site["position"])
        if position in sides:
            sides[position].extend(list_readings(store, str(site["code"]), parameter, since, until))
    upstream = ranking.mean(ranking.field_values(sides["upstream"], "value"), 3)
    downstream = ranking.mean(ranking.field_values(sides["downstream"], "value"), 3)
    delta = (
        round(downstream - upstream, 3) if upstream is not None and downstream is not None else None
    )
    deterioration = delta is not None and (
        delta < 0
        if parameter == "dissolved_oxygen"
        else abs(delta) >= 0.5
        if parameter == "ph"
        else delta > 0
    )
    return {
        "plant_code": plant["code"],
        "parameter": parameter,
        "unit": specs.PARAMETER_UNITS[parameter][0],
        "upstream_readings": len(sides["upstream"]),
        "downstream_readings": len(sides["downstream"]),
        "upstream_mean": upstream,
        "downstream_mean": downstream,
        "delta": delta,
        "delta_pct": ranking.pct(delta, upstream)
        if delta is not None and upstream is not None
        else None,
        "deterioration": deterioration,
        "partial": upstream is None or downstream is None,
    }


def trend(store: Store, site_code: str, parameter: str | None = None) -> dict[str, Any]:
    """Monthly readings, exceedances and per-parameter means."""
    site = get_site(store, site_code)
    rows = list_readings(store, str(site["code"]), parameter)
    entries = []
    for month, month_rows in ranking.monthly_groups(rows, "sampled_at"):
        entries.append(
            {
                "month": month,
                "readings": len(month_rows),
                "exceedances": sum(1 for r in month_rows if r["exceedance"]),
                "parameters": _by_parameter(month_rows),
            }
        )
    return {"site_code": site["code"], "months": entries, "partial": not entries}


def compare_sites(
    store: Store,
    parameter: str,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Rank sites by exceedance rate for one parameter, best first."""
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    summaries = []
    for site in list_sites(store, plant_code):
        rows = list_readings(store, str(site["code"]), parameter, since, until)
        summaries.append(
            {
                "site_code": site["code"],
                "plant_code": site["plant_code"],
                "position": site["position"],
                "partial": not rows,
                **_parameter_stats(rows),
            }
        )
    ranked = sorted(
        summaries,
        key=lambda s: (
            s["exceedance_pct"] is None,
            s["exceedance_pct"] or 0.0,
            s["exceedances"],
            s["site_code"],
        ),
    )
    measured = bool(ranked) and not ranked[0]["partial"]
    return {
        "parameter": parameter,
        "sites": ranked,
        "best_site": ranked[0]["site_code"] if measured else None,
        "partial": not ranked or any(site["partial"] for site in ranked),
    }
