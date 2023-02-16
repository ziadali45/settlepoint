"""Treatment plants and their process units (treatment trains)."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid_transition, not_found
from settlepoint.store import Store, require_actor

_PLANT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("offline", "decommissioned"),
    "offline": ("active", "decommissioned"),
    "decommissioned": (),
}
_UNIT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("out_of_service", "maintenance"),
    "out_of_service": ("in_service", "maintenance"),
    "maintenance": ("in_service", "out_of_service"),
}


def create_plant(
    store: Store, actor: str | None, code: str, name: str, design_flow_m3d: float
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    flow = specs.require_positive(design_flow_m3d, "design_flow_m3d")
    with store.transaction():
        if store.exists("plants", code):
            raise duplicate("plant", code)
        store.execute(
            "INSERT INTO plants (code, name, design_flow_m3d, status, created_at)"
            " VALUES (?, ?, ?, 'active', ?)",
            (code, name, flow, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "plant", code, name)
    return get_plant(store, code)


def get_plant(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM plants WHERE code = ?", (code,))
    if row is None:
        raise not_found("plant", code)
    return row


def list_plants(store: Store, status: str | None = None) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.PLANT_STATUSES, "status")
    return store.query_all(
        "SELECT * FROM plants WHERE (? IS NULL OR status = ?) ORDER BY code",
        (status, status),
    )


def set_plant_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.PLANT_STATUSES, "status")
    with store.transaction():
        plant = get_plant(store, code)
        current = str(plant["status"])
        if status != current and status not in _PLANT_TRANSITIONS[current]:
            raise invalid_transition("plant", current, status)
        store.execute("UPDATE plants SET status = ? WHERE code = ?", (status, plant["code"]))
        store.audit(actor, "status", "plant", str(plant["code"]), f"{current}->{status}")
    return get_plant(store, code)


def create_unit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    capacity_m3d: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.UNIT_KINDS, "kind")
    capacity = specs.require_positive(capacity_m3d, "capacity_m3d")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("process_units", code):
            raise duplicate("process unit", code)
        store.execute(
            "INSERT INTO process_units"
            " (code, plant_code, name, kind, capacity_m3d, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                capacity,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "process_unit", code, f"plant={plant['code']}")
    return get_unit(store, code)


def get_unit(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM process_units WHERE code = ?", (code,))
    if row is None:
        raise not_found("process unit", code)
    return row


def list_units(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.UNIT_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM process_units"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY plant_code, code",
        (plant, plant, status, status),
    )


def set_unit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.UNIT_STATUSES, "status")
    with store.transaction():
        unit = get_unit(store, code)
        current = str(unit["status"])
        if status != current and status not in _UNIT_TRANSITIONS[current]:
            raise invalid_transition("process unit", current, status)
        store.execute("UPDATE process_units SET status = ? WHERE code = ?", (status, unit["code"]))
        store.audit(actor, "status", "process_unit", str(unit["code"]), f"{current}->{status}")
    return get_unit(store, code)


def plant_capacity(store: Store, plant_code: str) -> dict[str, Any]:
    """In-service unit capacity versus design flow: the real bottleneck."""
    plant = get_plant(store, plant_code)
    row = store.query_one(
        "SELECT COUNT(*) AS units,"
        " COALESCE(SUM(CASE WHEN status = 'in_service' THEN capacity_m3d END), 0)"
        "   AS in_service_capacity_m3d,"
        " COALESCE(MIN(CASE WHEN status = 'in_service' THEN capacity_m3d END), 0)"
        "   AS bottleneck_m3d"
        " FROM process_units WHERE plant_code = ?",
        (plant["code"],),
    )
    assert row is not None
    design = float(plant["design_flow_m3d"])
    bottleneck = float(row["bottleneck_m3d"])
    return {
        "plant_code": plant["code"],
        "design_flow_m3d": design,
        "units": int(row["units"]),
        "in_service_capacity_m3d": float(row["in_service_capacity_m3d"]),
        "bottleneck_m3d": bottleneck,
        "headroom_pct": round(100.0 * bottleneck / design, 2) if bottleneck else 0.0,
    }
