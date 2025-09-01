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

import math
from datetime import timedelta
from typing import Any

from settlepoint import entities, plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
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
    storage_name: str,
    storage_kind: str,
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
            "name": specs.require_text(storage_name, "name"),
            "kind": specs.require_choice(storage_kind, STORAGE_KINDS, "kind"),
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


def set_storage_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a storage unit through its lifecycle; retiring needs empty."""
    actor = require_actor(actor)
    target = specs.require_choice(status, STORAGE_STATUSES, "status")
    with store.transaction():
        unit = store.fetch_code("sludge_storage_units", "sludge storage unit", code)
        specs.require_transition(
            "sludge storage unit", STORAGE_TRANSITIONS, str(unit["status"]), target
        )
        if target == "retired":
            level = latest_level(store, str(unit["code"]))
            if level is not None and float(level["level_wet_tonnes"]) > 0:
                raise conflict("storage unit still holds sludge; empty it before retiring")
        store.execute(
            "UPDATE sludge_storage_units SET status = ? WHERE code = ?", (target, unit["code"])
        )
        store.audit(actor, "status", "sludge_storage_unit", str(unit["code"]), target)
    return get_storage(store, str(unit["code"]))


def record_level(
    store: Store,
    actor: str | None,
    code: str,
    storage_code: str,
    read_on: str,
    level_wet_tonnes: float,
    source: str = "measured",
) -> Row:
    """Record one dated level; a unit has at most one reading a day."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(read_on, "read_on").isoformat()
    level = specs.require_non_negative(level_wet_tonnes, "level_wet_tonnes")
    checked_source = specs.require_choice(source, LEVEL_SOURCES, "source")
    with store.transaction():
        unit = store.fetch_code("sludge_storage_units", "sludge storage unit", storage_code)
        if unit["status"] == "retired":
            raise conflict("a retired storage unit takes no level readings")
        if level > float(unit["capacity_wet_tonnes"]):
            raise invalid("level_wet_tonnes", "exceeds the unit capacity")
        if store.exists("sludge_storage_levels", code):
            raise duplicate("sludge storage level", code)
        clash = store.query_one(
            "SELECT code FROM sludge_storage_levels WHERE storage_code = ? AND read_on = ?",
            (unit["code"], day),
        )
        if clash is not None:
            raise conflict(f"level for {day} is already recorded as {clash['code']}")
        store.insert_row(
            "sludge_storage_levels",
            {
                "code": code,
                "storage_code": unit["code"],
                "read_on": day,
                "level_wet_tonnes": level,
                "source": checked_source,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "level", "sludge_storage_unit", str(unit["code"]), f"{day} {level}")
    return store.fetch_code("sludge_storage_levels", "sludge storage level", code)


def storage_forecast(
    store: Store, plant_code: str, as_of: str | None = None, lookback_days: int = 28
) -> Row:
    """Days of storage left at recent production, per plant.

    Production is wet tonnes of batches produced in the lookback
    window ending at ``as_of``; level is the latest reading of each
    non-retired unit at or before that day. Days left is headroom
    divided by mean daily production, stated with both inputs so the
    figure can be reproduced; no production or no readings is a
    partial answer, never a silent zero.
    """
    plant = plants.get_plant(store, plant_code)
    day = specs.as_of_day(as_of)
    window = specs.require_whole(lookback_days, "lookback_days", 1, 365)
    since = day - timedelta(days=window - 1)
    produced = store.query_one_required(
        "SELECT COUNT(*) AS batches, COALESCE(SUM(wet_tonnes), 0) AS wet"
        " FROM sludge_batches WHERE plant_code = ? AND produced_on >= ?"
        " AND produced_on <= ? AND status <> 'rejected'",
        (plant["code"], since.isoformat(), day.isoformat()),
    )
    units = [
        unit for unit in list_storage(store, str(plant["code"])) if unit["status"] != "retired"
    ]
    levels = latest_levels(store, day.isoformat())
    entries = []
    for unit in units:
        dressed = _dress_with_level(unit, levels.get(str(unit["code"])))
        entries.append(
            {
                "storage_code": unit["code"],
                "kind": unit["kind"],
                "status": unit["status"],
                "capacity_wet_tonnes": unit["capacity_wet_tonnes"],
                "level_wet_tonnes": dressed["level_wet_tonnes"],
                "fill_pct": dressed["fill_pct"],
                "headroom_wet_tonnes": dressed["headroom_wet_tonnes"],
            }
        )
    capacity = round(sum(float(unit["capacity_wet_tonnes"]) for unit in units), 3)
    measured = [entry for entry in entries if entry["level_wet_tonnes"] is not None]
    held = round(sum(float(entry["level_wet_tonnes"]) for entry in measured), 3)
    headroom = round(capacity - held, 3) if measured else None
    daily = float(produced["wet"]) / window
    days_left = round(headroom / daily, 1) if headroom is not None and daily > 0 else None
    return {
        "plant_code": plant["code"],
        "as_of": day.isoformat(),
        "lookback_days": window,
        "units": entries,
        "capacity_wet_tonnes": capacity,
        "level_wet_tonnes": held if measured else None,
        "fill_pct": ranking.pct(held, capacity) if measured else None,
        "headroom_wet_tonnes": headroom,
        "produced_wet_tonnes": round(float(produced["wet"]), 3),
        "produced_batches": int(produced["batches"]),
        "daily_production_wet_tonnes": round(daily, 3),
        "days_of_storage": days_left,
        "full_on": (day + timedelta(days=math.ceil(days_left))).isoformat()
        if days_left is not None
        else None,
        "partial": not units or len(measured) != len(units) or daily <= 0,
    }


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
