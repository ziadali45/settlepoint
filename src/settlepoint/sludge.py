"""Sludge and biosolids handling.

A batch is tracked in wet tonnes and dry-solids percentage; dry tonnes
are what disposal routes charge for and what permits limit, so every
summary reports both. Batches move stored -> digesting -> digested ->
dewatered -> disposed, with rejected as the escape hatch for a batch
that fails quality checks.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, not_found
from settlepoint.plants import get_plant, get_unit
from settlepoint.store import Store, require_actor

_SLUDGE_SELECT = (
    "SELECT *, ROUND(wet_tonnes * dry_solids_pct / 100.0, 3) AS dry_tonnes FROM sludge_batches"
)


def create_sludge_batch(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    produced_on: str,
    wet_tonnes: float,
    dry_solids_pct: float,
    unit_code: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    produced = specs.parse_date(produced_on, "produced_on")
    wet = specs.require_positive(wet_tonnes, "wet_tonnes")
    dry_pct = specs.require_positive(dry_solids_pct, "dry_solids_pct")
    if dry_pct > 100:
        raise invalid("dry_solids_pct", "must not exceed 100")
    with store.transaction():
        plant = get_plant(store, plant_code)
        unit = get_unit(store, unit_code) if unit_code else None
        if unit is not None and unit["plant_code"] != plant["code"]:
            raise invalid("unit", "belongs to a different plant")
        if store.exists("sludge_batches", code):
            raise duplicate("sludge batch", code)
        store.execute(
            "INSERT INTO sludge_batches"
            " (code, plant_code, unit_code, produced_on, wet_tonnes, dry_solids_pct,"
            "  status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'stored', ?)",
            (
                code,
                plant["code"],
                unit["code"] if unit else None,
                produced.isoformat(),
                wet,
                dry_pct,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sludge_batch", code, f"plant={plant['code']}")
    return get_sludge_batch(store, code)


def get_sludge_batch(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(_SLUDGE_SELECT + " WHERE code = ?", (code,))
    if row is None:
        raise not_found("sludge batch", code)
    return row


def list_sludge_batches(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.SLUDGE_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        _SLUDGE_SELECT + " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY produced_on DESC, code DESC",
        (plant, plant, status, status),
    )
