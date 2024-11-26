"""Treatment plants and their process units (treatment trains)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate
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
    return store.fetch_code("plants", "plant", code)


def list_plants(store: Store, status: str | None = None) -> list[dict[str, Any]]:
    return store.list_rows(
        "plants", "code", {"status": specs.optional_choice(status, specs.PLANT_STATUSES, "status")}
    )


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
            (code, plant["code"], name, kind, capacity, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "process_unit", code, f"plant={plant['code']}")
    return get_unit(store, code)


def get_unit(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("process_units", "process unit", code)


def list_units(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_plant_status(
        "process_units", "plant_code, code", plant_code, status, specs.UNIT_STATUSES
    )


@dataclass(frozen=True)
class _StatusShape:
    """One plant/unit lifecycle: table, naming, transitions, getter.

    Plants and units cannot use ``entities.status_setter`` (that
    module builds on ``get_plant`` here), so their shared
    validate-update-audit sequence lives in this module instead.
    Table names are module constants, never input.
    """

    table: str
    label: str
    audit_entity: str
    transitions: dict[str, tuple[str, ...]]
    statuses: tuple[str, ...]
    get_fn: Callable[[Store, str], dict[str, Any]]


def _set_status(
    store: Store, actor: str | None, code: str, status: str, shape: _StatusShape
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, shape.statuses, "status")
    with store.transaction():
        entity = shape.get_fn(store, code)
        current = str(entity["status"])
        specs.require_transition(shape.label, shape.transitions, current, status, allow_same=True)
        store.execute(
            f"UPDATE {shape.table} SET status = ? WHERE code = ?", (status, entity["code"])
        )
        store.audit(
            actor, "status", shape.audit_entity, str(entity["code"]), f"{current}->{status}"
        )
    return shape.get_fn(store, code)


_PLANT_STATUS = _StatusShape(
    "plants", "plant", "plant", _PLANT_TRANSITIONS, specs.PLANT_STATUSES, get_plant
)
_UNIT_STATUS = _StatusShape(
    "process_units",
    "process unit",
    "process_unit",
    _UNIT_TRANSITIONS,
    specs.UNIT_STATUSES,
    get_unit,
)


def set_plant_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    return _set_status(store, actor, code, status, _PLANT_STATUS)


def set_unit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    return _set_status(store, actor, code, status, _UNIT_STATUS)


def plant_capacity(store: Store, plant_code: str) -> dict[str, Any]:
    """In-service unit capacity versus design flow: the real bottleneck."""
    plant = get_plant(store, plant_code)
    row = store.query_one_required(
        "SELECT COUNT(*) AS units,"
        " COALESCE(SUM(CASE WHEN status = 'in_service' THEN capacity_m3d END), 0)"
        "   AS in_service_capacity_m3d,"
        " COALESCE(MIN(CASE WHEN status = 'in_service' THEN capacity_m3d END), 0)"
        "   AS bottleneck_m3d"
        " FROM process_units WHERE plant_code = ?",
        (plant["code"],),
    )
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
