"""Treatment chemicals: catalogue, per-plant stock, dosing movements."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, insufficient, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def create_chemical(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    unit: str,
    *,
    reorder_level: float = 0.0,
    unit_cost_cents: int = 0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    unit = specs.require_text(unit, "unit", max_length=32)
    reorder = specs.require_non_negative(reorder_level, "reorder_level")
    if unit_cost_cents < 0:
        raise invalid("unit_cost_cents", "must not be negative")
    with store.transaction():
        if store.exists("chemicals", code):
            raise duplicate("chemical", code)
        store.execute(
            "INSERT INTO chemicals (code, name, unit, reorder_level, unit_cost_cents,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (code, name, unit, reorder, unit_cost_cents, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "chemical", code, name)
    return get_chemical(store, code)


def get_chemical(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("chemicals", "chemical", code)


def list_chemicals(store: Store) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT c.*, COALESCE(SUM(s.quantity), 0) AS total_stock"
        " FROM chemicals c LEFT JOIN chemical_stock s ON s.chemical_code = c.code"
        " GROUP BY c.code ORDER BY c.code"
    )


def _move(
    store: Store,
    actor: str,
    plant_code: str,
    chemical_code: str,
    delta: float,
    reason: str,
    note: str,
) -> dict[str, Any]:
    with store.transaction():
        plant = get_plant(store, plant_code)
        chemical = get_chemical(store, chemical_code)
        row = store.query_one(
            "SELECT quantity FROM chemical_stock WHERE plant_code = ? AND chemical_code = ?",
            (plant["code"], chemical["code"]),
        )
        current = float(row["quantity"]) if row else 0.0
        updated = current + delta
        if updated < 0:
            raise insufficient(
                f"{chemical['code']} at {plant['code']}: have {current} {chemical['unit']},"
                f" movement {delta} would go negative"
            )
        store.execute(
            "INSERT INTO chemical_stock (plant_code, chemical_code, quantity)"
            " VALUES (?, ?, ?)"
            " ON CONFLICT (plant_code, chemical_code) DO UPDATE SET quantity = excluded.quantity",
            (plant["code"], chemical["code"], updated),
        )
        store.execute(
            "INSERT INTO chemical_movements"
            " (plant_code, chemical_code, delta, reason, note, actor, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                plant["code"],
                chemical["code"],
                delta,
                reason,
                note,
                actor,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            f"stock_{reason}",
            "chemical",
            str(chemical["code"]),
            f"plant={plant['code']} delta={delta} balance={updated}",
        )
    return stock_level(store, plant_code, chemical_code)


def _quantity_move(
    store: Store,
    actor: str | None,
    plant_code: str,
    chemical_code: str,
    quantity: float,
    reason: str,
    note: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    quantity = specs.require_positive(quantity, "quantity")
    delta = quantity if reason == "delivery" else -quantity
    return _move(store, actor, plant_code, chemical_code, delta, reason, note.strip())


def receive_stock(
    store: Store,
    actor: str | None,
    plant_code: str,
    chemical_code: str,
    quantity_received: float,
    note: str = "",
) -> dict[str, Any]:
    return _quantity_move(
        store, actor, plant_code, chemical_code, quantity_received, "delivery", note
    )


def dose_chemical(
    store: Store,
    actor: str | None,
    plant_code: str,
    chemical_code: str,
    quantity_dosed: float,
    note: str = "",
) -> dict[str, Any]:
    return _quantity_move(store, actor, plant_code, chemical_code, quantity_dosed, "dosing", note)


def adjust_stock(
    store: Store,
    actor: str | None,
    plant_code: str,
    chemical_code: str,
    delta: float,
    reason: str,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    reason = specs.require_choice(reason, specs.MOVEMENT_REASONS, "reason")
    if delta == 0:
        raise invalid("delta", "must not be zero")
    specs.require_non_negative(abs(delta), "delta")
    return _move(store, actor, plant_code, chemical_code, delta, reason, note.strip())


def stock_level(store: Store, plant_code: str, chemical_code: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    chemical = get_chemical(store, chemical_code)
    row = store.query_one(
        "SELECT quantity FROM chemical_stock WHERE plant_code = ? AND chemical_code = ?",
        (plant["code"], chemical["code"]),
    )
    quantity = float(row["quantity"]) if row else 0.0
    return {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "quantity": quantity,
        "unit": chemical["unit"],
        "reorder_level": chemical["reorder_level"],
        "below_reorder": quantity <= float(chemical["reorder_level"]),
        "value_cents": round(quantity * int(chemical["unit_cost_cents"])),
    }


def list_stock(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT s.plant_code, s.chemical_code, s.quantity, c.unit, c.reorder_level,"
        " c.unit_cost_cents,"
        " CAST(ROUND(s.quantity * c.unit_cost_cents) AS INTEGER) AS value_cents,"
        " (s.quantity <= c.reorder_level) AS below_reorder"
        " FROM chemical_stock s JOIN chemicals c ON c.code = s.chemical_code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " ORDER BY s.plant_code, s.chemical_code",
        (plant, plant),
    )


def reorder_alerts(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    return [row for row in list_stock(store, plant_code) if row["below_reorder"]]


def list_movements(
    store: Store, plant_code: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    if limit < 1 or limit > 10000:
        raise invalid("limit", "must be between 1 and 10000")
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM chemical_movements WHERE (? IS NULL OR plant_code = ?)"
        " ORDER BY id DESC LIMIT ?",
        (plant, plant, limit),
    )


def dosing_summary(store: Store, plant_code: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT chemical_code, reason, SUM(delta) AS net_delta, COUNT(*) AS movements"
        " FROM chemical_movements WHERE plant_code = ?"
        " GROUP BY chemical_code, reason ORDER BY chemical_code, reason",
        (plant["code"],),
    )
    stock = list_stock(store, str(plant["code"]))
    return {
        "plant_code": plant["code"],
        "movements_by_reason": rows,
        "stock": stock,
        "stock_value_cents": sum(int(r["value_cents"]) for r in stock),
    }
