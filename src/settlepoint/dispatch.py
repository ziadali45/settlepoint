"""CHP units available for biogas dispatch.

A dispatchable engine is more than a nameplate: part-load
electrical efficiency falls away below full load, it will not run
stably under a minimum load, short runs wear the starter, and
every start costs money. This module owns that registry and the
efficiency curve the planner interpolates; ``dispatch_plan``
owns the hourly allocation itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

UNIT_STATUSES = ("in_service", "standby", "maintenance", "out_of_service")
UNIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "maintenance", "out_of_service"),
    "standby": ("in_service", "maintenance", "out_of_service"),
    "maintenance": ("standby", "out_of_service"),
    "out_of_service": ("maintenance",),
}
MAX_EFFICIENCY_PCT = 70.0
MAX_HEAT_RATIO = 3.0


def _whole(value: int, field: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number")
    if not low <= value <= high:
        raise invalid(field, f"must be between {low} and {high}")
    return value


def create_unit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    capacity_kw: float,
    *,
    min_load_pct: float = 50.0,
    min_run_hours: int = 2,
    start_cost_cents: int = 0,
    heat_ratio: float = 1.1,
) -> dict[str, Any]:
    """Register one engine; it cannot dispatch until a curve is set."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    capacity = specs.require_positive(capacity_kw, "capacity_kw")
    floor = specs.require_positive(min_load_pct, "min_load_pct")
    if floor > 100.0:
        raise invalid("min_load_pct", "must not exceed 100")
    run_hours = _whole(min_run_hours, "min_run_hours", 1, 24)
    start_cost = _whole(start_cost_cents, "start_cost_cents", 0, 10_000_000)
    ratio = specs.require_positive(heat_ratio, "heat_ratio")
    if ratio > MAX_HEAT_RATIO:
        raise invalid("heat_ratio", f"must not exceed {MAX_HEAT_RATIO:g} kWh heat per kWh")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("chp_units", code):
            raise duplicate("CHP unit", code)
        store.execute(
            "INSERT INTO chp_units (code, plant_code, name, capacity_kw, min_load_pct,"
            " min_run_hours, start_cost_cents, heat_ratio, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                capacity,
                floor,
                run_hours,
                start_cost,
                ratio,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "chp_unit", code, f"plant={plant['code']}")
    return get_unit(store, code)


def curve_points(store: Store, unit_code: str) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT load_pct, efficiency_pct FROM chp_unit_curve WHERE unit_code = ? ORDER BY load_pct",
        (unit_code,),
    )


def _dress(unit: dict[str, Any], points: list[dict[str, Any]]) -> dict[str, Any]:
    dressed = dict(unit)
    dressed["curve"] = points
    dressed["min_load_kw"] = round(
        float(unit["capacity_kw"]) * float(unit["min_load_pct"]) / 100.0, 2
    )
    dressed["full_load_efficiency_pct"] = round(efficiency_at(points, 100.0), 2) if points else None
    dressed["dispatchable"] = unit["status"] == "in_service" and bool(points)
    return dressed


def get_unit(store: Store, code: str) -> dict[str, Any]:
    unit = store.fetch_code("chp_units", "CHP unit", code)
    return _dress(unit, curve_points(store, str(unit["code"])))


def efficiency_at(points: Sequence[dict[str, Any]], load_pct: float) -> float:
    """Electrical efficiency percent at a load, linearly interpolated.

    Outside the measured span the nearest point holds flat rather
    than extrapolating a slope the engine was never tested on.
    """
    if not points:
        raise invalid("points", "no efficiency curve is set")
    load = specs.require_positive(load_pct, "load_pct")
    ordered = sorted(points, key=lambda point: float(point["load_pct"]))
    if load <= float(ordered[0]["load_pct"]):
        return float(ordered[0]["efficiency_pct"])
    for lower, upper in pairwise(ordered):
        low_load, high_load = float(lower["load_pct"]), float(upper["load_pct"])
        if load <= high_load:
            span = high_load - low_load
            share = (load - low_load) / span if span else 0.0
            low_eff = float(lower["efficiency_pct"])
            return low_eff + share * (float(upper["efficiency_pct"]) - low_eff)
    return float(ordered[-1]["efficiency_pct"])


def parse_curve(text: str) -> list[tuple[float, float]]:
    """Parse ``50:32,75:36,100:38`` load:efficiency pairs from the CLI."""
    points: list[tuple[float, float]] = []
    for chunk in text.split(","):
        load_text, colon, efficiency_text = chunk.partition(":")
        if not colon:
            raise invalid("points", "each point must be load_pct:efficiency_pct")
        try:
            points.append((float(load_text), float(efficiency_text)))
        except ValueError:
            raise invalid("points", f"cannot parse point {chunk.strip()!r}") from None
    if not points:
        raise invalid("points", "at least two points are required")
    return points


def _check_points(
    points: Sequence[tuple[float, float]], min_load_pct: float
) -> list[tuple[float, float]]:
    if len(points) < 2:
        raise invalid("points", "at least two points are required")
    checked = [
        (
            specs.require_positive(load, "load_pct"),
            specs.require_positive(efficiency, "efficiency_pct"),
        )
        for load, efficiency in points
    ]
    for load, efficiency in checked:
        if load > 100.0:
            raise invalid("load_pct", "must not exceed 100")
        if efficiency > MAX_EFFICIENCY_PCT:
            raise invalid("efficiency_pct", f"must not exceed {MAX_EFFICIENCY_PCT:g}")
    loads = [load for load, _ in checked]
    if loads != sorted(set(loads)):
        raise invalid("points", "load points must strictly increase")
    if checked[0][0] > min_load_pct:
        raise invalid("points", "first point must cover the minimum load")
    if checked[-1][0] != 100.0:
        raise invalid("points", "last point must be full load (100)")
    return checked


def set_curve(
    store: Store, actor: str | None, code: str, points: Sequence[tuple[float, float]]
) -> dict[str, Any]:
    """Replace a unit's whole part-load curve in one transaction."""
    actor = require_actor(actor)
    with store.transaction():
        unit = store.fetch_code("chp_units", "CHP unit", code)
        checked = _check_points(points, float(unit["min_load_pct"]))
        store.execute("DELETE FROM chp_unit_curve WHERE unit_code = ?", (unit["code"],))
        for load, efficiency in checked:
            store.execute(
                "INSERT INTO chp_unit_curve (unit_code, load_pct, efficiency_pct) VALUES (?, ?, ?)",
                (unit["code"], load, efficiency),
            )
        store.audit(actor, "curve", "chp_unit", str(unit["code"]), f"{len(checked)} points")
    return get_unit(store, str(unit["code"]))


def list_units(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    """Units with curves attached, fetched in two queries, not one per unit."""
    rows = store.list_plant_status(
        "chp_units", "plant_code, code", plant_code, status, UNIT_STATUSES
    )
    curves: dict[str, list[dict[str, Any]]] = {}
    for point in store.query_all(
        "SELECT unit_code, load_pct, efficiency_pct FROM chp_unit_curve"
        " ORDER BY unit_code, load_pct"
    ):
        curves.setdefault(str(point.pop("unit_code")), []).append(point)
    return [_dress(row, curves.get(str(row["code"]), [])) for row in rows]


def set_unit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    return ranking.set_entity_status(
        store,
        actor,
        "chp_units",
        "CHP unit",
        "chp_unit",
        UNIT_TRANSITIONS,
        UNIT_STATUSES,
        get_unit,
        code,
        status,
    )
