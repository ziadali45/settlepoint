"""The shared sludge haul vehicle fleet.

Each vehicle is homed at a plant but usable fleet-wide; it states a
wet capacity, the dry-solids band it may carry, exact-cent load
pricing (fixed per load plus a per-kilometre rate charged on the
round trip) and a fleet emission factor. Dated availability states
how many loads a vehicle may run on one day. Storage units and levels
live in ``sludge_logistics``; optimisation runs that assign batches
to outlets and vehicles live in ``sludge_logistics_runs``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.entities import Registry, create_plant_entity, status_setter
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
VEHICLE_STATUSES = ("available", "maintenance", "retired")
VEHICLE_TRANSITIONS = {
    "available": ("maintenance", "retired"),
    "maintenance": ("available", "retired"),
    "retired": (),
}
VEHICLE_REGISTRY = Registry(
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
    return create_plant_entity(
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


set_vehicle_status = status_setter(
    VEHICLE_REGISTRY, VEHICLE_TRANSITIONS, VEHICLE_STATUSES, get_vehicle
)


def vehicle_load_cost_cents(vehicle: Row, distance_km: float) -> int:
    """Exact cents for one load: fixed fee plus round-trip kilometres."""
    distance_cents = int(vehicle["cost_cents_per_km"]) * 2.0 * distance_km
    return int(vehicle["fixed_cents_per_load"]) + int(distance_cents + 0.5)


def vehicle_load_co2_kg(vehicle: Row, distance_km: float) -> float:
    """Fleet emissions for one load on the round trip, kilograms."""
    return round(float(vehicle["co2_kg_per_km"]) * 2.0 * distance_km, 2)


def vehicle_ds_reasons(vehicle: Row, dry_solids_pct: float) -> list[str]:
    """Why a vehicle cannot carry cake of this dryness; empty is fine."""
    if vehicle["status"] != "available":
        return [f"vehicle_{vehicle['status']}"]
    if dry_solids_pct < float(vehicle["min_dry_solids_pct"]):
        return ["cake_too_wet_for_vehicle"]
    if dry_solids_pct > float(vehicle["max_dry_solids_pct"]):
        return ["cake_too_dry_for_vehicle"]
    return []


def set_availability(
    store: Store,
    actor: str | None,
    code: str,
    vehicle_code: str,
    available_on: str,
    loads_available: int,
) -> Row:
    """State how many loads a vehicle may run on one day.

    Days with no stated availability default to the vehicle's
    ``max_loads_per_day`` while it is available; stating zero is how
    a day off, inspection or driver absence is recorded.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(available_on, "available_on").isoformat()
    loads = specs.require_whole(loads_available, "loads_available", 0, 20)
    with store.transaction():
        vehicle = store.fetch_code("sludge_haul_vehicles", "sludge haul vehicle", vehicle_code)
        if vehicle["status"] == "retired":
            raise conflict("a retired vehicle takes no availability")
        if loads > int(vehicle["max_loads_per_day"]):
            raise invalid("loads_available", "exceeds the vehicle daily load maximum")
        if store.exists("sludge_vehicle_availability", code):
            raise duplicate("vehicle availability", code)
        clash = store.query_one(
            "SELECT code FROM sludge_vehicle_availability"
            " WHERE vehicle_code = ? AND available_on = ?",
            (vehicle["code"], day),
        )
        if clash is not None:
            raise conflict(f"availability for {day} is already stated as {clash['code']}")
        now = specs.format_datetime(specs.now_utc())
        store.insert_row(
            "sludge_vehicle_availability",
            {
                "code": code,
                "vehicle_code": vehicle["code"],
                "available_on": day,
                "loads_available": loads,
                "created_at": now,
                "updated_at": now,
            },
        )
        store.audit(actor, "availability", "sludge_haul_vehicle", str(vehicle["code"]), day)
    return store.fetch_code("sludge_vehicle_availability", "vehicle availability", code)


def list_availability(
    store: Store, vehicle_code: str, since: str | None = None, until: str | None = None
) -> list[Row]:
    vehicle = store.fetch_code("sludge_haul_vehicles", "sludge haul vehicle", vehicle_code)
    return store.query_all(
        "SELECT * FROM sludge_vehicle_availability WHERE vehicle_code = ?"
        " AND (? IS NULL OR available_on >= ?) AND (? IS NULL OR available_on <= ?)"
        " ORDER BY available_on, code",
        (vehicle["code"], *specs.optional_date_range(since, until)),
    )


def availability_by_day(
    store: Store, vehicles: list[Row], days: list[str]
) -> dict[tuple[str, str], int]:
    """Load slots per vehicle-day; unstated days use the daily maximum."""
    stated: dict[tuple[str, str], int] = {}
    if vehicles and days:
        rows = store.query_all(
            "SELECT vehicle_code, available_on, loads_available"
            " FROM sludge_vehicle_availability"
            " WHERE available_on >= ? AND available_on <= ?",
            (min(days), max(days)),
        )
        stated = {
            (str(row["vehicle_code"]), str(row["available_on"])): int(row["loads_available"])
            for row in rows
        }
    slots: dict[tuple[str, str], int] = {}
    for vehicle in vehicles:
        for day in days:
            default = int(vehicle["max_loads_per_day"]) if vehicle["status"] == "available" else 0
            slots[(str(vehicle["code"]), day)] = stated.get((str(vehicle["code"]), day), default)
    return slots
