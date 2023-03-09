"""Sewer network: catchments draining to a treatment plant.

A catchment is the area whose sewage reaches one plant. Manholes, pipe
segments, inspections, and overflow events hang off catchments; those
live in ``network_assets`` and ``network_events`` so each module stays
focused on one part of the network.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, invalid_transition, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_CATCHMENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("offline", "decommissioned"),
    "offline": ("active", "decommissioned"),
    "decommissioned": (),
}

_CATCHMENT_SELECT = (
    "SELECT c.*, "
    "(SELECT COUNT(*) FROM manholes m WHERE m.catchment_code = c.code) AS manholes, "
    "(SELECT COUNT(*) FROM pipe_segments p WHERE p.catchment_code = c.code) AS pipe_segments, "
    "(SELECT COALESCE(SUM(p.length_m), 0) FROM pipe_segments p "
    " WHERE p.catchment_code = c.code AND p.status = 'in_service') AS in_service_length_m "
    "FROM catchments c"
)


def create_catchment(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    area_ha: float,
    population_equivalent: int = 0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    area = specs.require_positive(area_ha, "area_ha")
    if isinstance(population_equivalent, bool) or not isinstance(population_equivalent, int):
        raise invalid("population_equivalent", "must be a whole number")
    if population_equivalent < 0:
        raise invalid("population_equivalent", "must not be negative")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if plant["status"] == "decommissioned":
            raise conflict(f"plant {plant['code']} is decommissioned")
        if store.exists("catchments", code):
            raise duplicate("catchment", code)
        store.execute(
            "INSERT INTO catchments"
            " (code, plant_code, name, area_ha, population_equivalent, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                name,
                area,
                population_equivalent,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "catchment", code, f"plant={plant['code']}")
    return get_catchment(store, code)


def get_catchment(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(_CATCHMENT_SELECT + " WHERE c.code = ?", (code,))
    if row is None:
        raise not_found("catchment", code)
    return row


def list_catchments(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.CATCHMENT_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        _CATCHMENT_SELECT + " WHERE (? IS NULL OR c.plant_code = ?) AND (? IS NULL OR c.status = ?)"
        " ORDER BY c.plant_code, c.code",
        (plant, plant, status, status),
    )


def set_catchment_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.CATCHMENT_STATUSES, "status")
    with store.transaction():
        catchment = get_catchment(store, code)
        current = str(catchment["status"])
        if status != current and status not in _CATCHMENT_TRANSITIONS[current]:
            raise invalid_transition("catchment", current, status)
        if status == "decommissioned" and int(catchment["manholes"]) > 0:
            open_row = store.query_one(
                "SELECT COUNT(*) AS n FROM overflow_events"
                " WHERE catchment_code = ? AND status != 'closed'",
                (catchment["code"],),
            )
            if open_row and int(open_row["n"]) > 0:
                raise conflict("catchment has open overflow events")
        store.execute(
            "UPDATE catchments SET status = ? WHERE code = ?", (status, catchment["code"])
        )
        store.audit(actor, "status", "catchment", str(catchment["code"]), f"{current}->{status}")
    return get_catchment(store, code)
