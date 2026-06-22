"""The shared sludge haul vehicle fleet.

Each vehicle is homed at a plant but usable fleet-wide; it states a
wet capacity, the dry-solids band it may carry, exact-cent load
pricing (fixed per load plus a per-kilometre rate charged on the
round trip) and a fleet emission factor. Storage units and levels
live in ``sludge_logistics``; optimisation runs that assign batches
to outlets and vehicles live in ``sludge_logistics_runs``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
VEHICLE_STATUSES = ("available", "maintenance", "retired")
VEHICLE_TRANSITIONS = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available", "retired"),
    "retired": (),
}
VEHICLE_REGISTRY = entities.Registry(
    "sludge_haul_vehicles", "sludge haul vehicle", "sludge_haul_vehicle"
)


def create_vehicle(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    capacity_wet_tonnes: float,
    min_dry_solids_pct: float,
    max_dry_solids_pct: float,
    *,
    fixed_per_load: str = "0",
    cost_per_km: str = "0",
    co2_kg_per_km: float = 0.0,
    max_loads_per_day: int = 1,
) -> Row:
    """Register a haul vehicle homed at a plant, usable fleet-wide."""
    low = specs.require_non_negative(min_dry_solids_pct, "min_dry_solids_pct")
    high = specs.require_non_negative(max_dry_solids_pct, "max_dry_solids_pct")
    if high > 100 or low > high:
        raise invalid("dry_solids_pct", "band must satisfy 0 <= min <= max <= 100")
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        VEHICLE_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "capacity_wet_tonnes": specs.require_positive(
                capacity_wet_tonnes, "capacity_wet_tonnes"
            ),
            "min_dry_solids_pct": low,
            "max_dry_solids_pct": high,
            "fixed_cents_per_load": specs.parse_money_cents(fixed_per_load, "fixed_per_load"),
            "cost_cents_per_km": specs.parse_money_cents(cost_per_km, "cost_per_km"),
            "co2_kg_per_km": specs.require_non_negative(co2_kg_per_km, "co2_kg_per_km"),
            "max_loads_per_day": specs.require_whole(max_loads_per_day, "max_loads_per_day", 1, 20),
            "status": "available",
        },
        get_vehicle,
    )


def _dress_vehicle(vehicle: Row) -> Row:
    return {
        **vehicle,
        "fixed_per_load": specs.format_money(int(vehicle["fixed_cents_per_load"])),
        "cost_per_km": specs.format_money(int(vehicle["cost_cents_per_km"])),
    }


def get_vehicle(store: Store, code: str) -> Row:
    return _dress_vehicle(store.fetch_code("sludge_haul_vehicles", "sludge haul vehicle", code))


def list_vehicles(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    rows = store.list_rows(
        "sludge_haul_vehicles",
        "plant_code, code",
        specs.code_status_filters("plant_code", plant_code, "plant", status, VEHICLE_STATUSES),
    )
    return [_dress_vehicle(row) for row in rows]


set_vehicle_status = entities.status_setter(
    VEHICLE_REGISTRY, VEHICLE_TRANSITIONS, VEHICLE_STATUSES, get_vehicle
)
