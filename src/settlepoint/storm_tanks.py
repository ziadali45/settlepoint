"""Storm-tank storage, emptying rules and spill accounting.

A storm tank only protects the receiving water if it is empty
when the next storm arrives. Fills, empties and spills are
recorded against the tank's own level accounting: a fill cannot
take the level past capacity (the excess is a spill, named as
one), an empty cannot remove more than is stored, and every
fill starts an emptying deadline the readiness report checks.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("out_of_service", "maintenance"),
    "out_of_service": ("in_service", "maintenance"),
    "maintenance": ("in_service", "out_of_service"),
}


def create_tank(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    capacity_m3: float,
    max_emptying_rate_m3h: float,
    *,
    surface_area_m2: float | None = None,
    empty_within_hours: float = 24.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    capacity = specs.require_positive(capacity_m3, "capacity_m3")
    rate = specs.require_positive(max_emptying_rate_m3h, "max_emptying_rate_m3h")
    area = (
        None
        if surface_area_m2 is None
        else specs.require_positive(surface_area_m2, "surface_area_m2")
    )
    deadline = specs.require_positive(empty_within_hours, "empty_within_hours")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("storm_tanks", code):
            raise duplicate("storm tank", code)
        store.execute(
            "INSERT INTO storm_tanks (code, plant_code, name, capacity_m3,"
            " surface_area_m2, max_emptying_rate_m3h, empty_within_hours,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                capacity,
                area,
                rate,
                deadline,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "storm_tank", code, str(plant["code"]))
    return get_tank(store, code)


def current_level(store: Store, tank_code: str) -> float:
    """Stored volume from the latest level-bearing event."""
    row = store.query_one(
        "SELECT level_after_m3 FROM storm_tank_events WHERE tank_code = ?"
        " ORDER BY started_at DESC, code DESC LIMIT 1",
        (tank_code,),
    )
    return float(row["level_after_m3"]) if row else 0.0


def get_tank(store: Store, code: str) -> dict[str, Any]:
    tank = store.fetch_code("storm_tanks", "storm tank", code)
    level = current_level(store, str(tank["code"]))
    return {
        **tank,
        "current_level_m3": level,
        "available_m3": round(float(tank["capacity_m3"]) - level, 1),
        "full_pct": ranking.pct(level, float(tank["capacity_m3"])),
    }


def list_tanks(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "storm_tanks", "plant_code, code", plant_code, status, specs.STORM_TANK_STATUSES
    )
    return [get_tank(store, str(row["code"])) for row in rows]
