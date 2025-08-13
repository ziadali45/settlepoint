"""Sludge storage capacity and the haul vehicle fleet.

Storage units (silos, tanks, bays, lagoons) hold wet cake between
dewatering and haulage; dated level readings say how full each unit
is, and the forecast turns recent batch production into days of
storage left. Vehicles are the shared haul fleet: each states a wet
capacity, the dry-solids band it may carry, exact-cent load pricing
(fixed per load plus a per-kilometre rate charged on the round trip)
and a fleet emission factor. Optimisation runs that assign batches
to outlets and vehicles live in ``sludge_logistics_runs``; weekly
reporting lives in ``sludge_logistics_reports``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, ranking, specs
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
STORAGE_KINDS = ("silo", "tank", "bay", "lagoon", "other")
STORAGE_STATUSES = ("active", "maintenance", "retired")
STORAGE_TRANSITIONS = {
    "active": ("maintenance", "retired"),
    "maintenance": ("active", "retired"),
    "retired": (),
}
LEVEL_SOURCES = ("measured", "estimated")
VEHICLE_STATUSES = ("available", "maintenance", "retired")
VEHICLE_TRANSITIONS = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available", "retired"),
    "retired": (),
}
STORAGE_REGISTRY = entities.Registry(
    "sludge_storage_units", "sludge storage unit", "sludge_storage_unit"
)
VEHICLE_REGISTRY = entities.Registry(
    "sludge_haul_vehicles", "sludge haul vehicle", "sludge_haul_vehicle"
)


def create_storage(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    capacity_wet_tonnes: float,
) -> Row:
    """Register a storage unit at a plant with its wet capacity."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        STORAGE_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "kind": specs.require_choice(kind, STORAGE_KINDS, "kind"),
            "capacity_wet_tonnes": specs.require_positive(
                capacity_wet_tonnes, "capacity_wet_tonnes"
            ),
            "status": "active",
        },
        get_storage,
    )


def latest_level(store: Store, storage_code: str, as_of: str | None = None) -> Row | None:
    """Most recent level reading for one unit, optionally as of a day."""
    return store.query_one(
        "SELECT * FROM sludge_storage_levels WHERE storage_code = ?"
        " AND (? IS NULL OR read_on <= ?) ORDER BY read_on DESC, code DESC LIMIT 1",
        (storage_code, as_of, as_of),
    )


def get_storage(store: Store, code: str) -> Row:
    unit = store.fetch_code("sludge_storage_units", "sludge storage unit", code)
    return _dress_with_level(unit, latest_level(store, str(unit["code"])))


def list_storage(
    store: Store, plant_code: str | None = None, status: str | None = None, kind: str | None = None
) -> list[Row]:
    rows = store.list_rows(
        "sludge_storage_units",
        "plant_code, code",
        {
            **specs.code_status_filters(
                "plant_code", plant_code, "plant", status, STORAGE_STATUSES
            ),
            "kind": specs.optional_choice(kind, STORAGE_KINDS, "kind"),
        },
    )
    levels = latest_levels(store, as_of=None)
    return [_dress_with_level(row, levels.get(str(row["code"]))) for row in rows]


def latest_levels(store: Store, as_of: str | None = None) -> dict[str, Row]:
    """Latest level per storage unit in one windowed query."""
    rows = store.query_all(
        "SELECT storage_code, read_on, level_wet_tonnes, source FROM ("
        " SELECT *, ROW_NUMBER() OVER (PARTITION BY storage_code"
        "  ORDER BY read_on DESC, code DESC) AS rn"
        " FROM sludge_storage_levels WHERE (? IS NULL OR read_on <= ?)"
        ") WHERE rn = 1",
        (as_of, as_of),
    )
    return {str(row["storage_code"]): row for row in rows}


def _dress_with_level(unit: Row, level: Row | None) -> Row:
    capacity = float(unit["capacity_wet_tonnes"])
    held = float(level["level_wet_tonnes"]) if level else None
    return {
        **unit,
        "level_wet_tonnes": held,
        "level_read_on": level["read_on"] if level else None,
        "level_source": level["source"] if level else None,
        "fill_pct": ranking.pct(held, capacity) if held is not None else None,
        "headroom_wet_tonnes": round(capacity - held, 3) if held is not None else None,
    }
