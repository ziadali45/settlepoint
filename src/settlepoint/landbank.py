"""Sludge landbank: fields, applications and nutrient loading limits.

Biosolids recycling is limited by nutrient loading, not by how much
cake the works produces. Each field carries annual nitrogen and
phosphorus ceilings per hectare; an application that would push
the rolling twelve-month loading past either ceiling is refused
before the load leaves, with the headroom stated so the operator
can split the load across fields instead.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor


def create_field(
    store: Store,
    actor: str | None,
    code: str,
    name: str,
    area_ha: float,
    *,
    nitrogen_limit_kg_ha: float = 250.0,
    phosphorus_limit_kg_ha: float = 80.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    area = specs.require_positive(area_ha, "area_ha")
    nitrogen_limit = specs.require_positive(nitrogen_limit_kg_ha, "nitrogen_limit_kg_ha")
    phosphorus_limit = specs.require_positive(phosphorus_limit_kg_ha, "phosphorus_limit_kg_ha")
    with store.transaction():
        if store.exists("land_fields", code):
            raise duplicate("land field", code)
        store.execute(
            "INSERT INTO land_fields (code, name, area_ha, nitrogen_limit_kg_ha,"
            " phosphorus_limit_kg_ha, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'available', ?)",
            (
                code,
                name,
                area,
                nitrogen_limit,
                phosphorus_limit,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "land_field", code, f"{area:g} ha")
    return get_field(store, code)


def get_field(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("land_fields", "land field", code)


def list_fields(store: Store, status: str | None = None) -> list[dict[str, Any]]:
    checked = specs.optional_choice(status, specs.FIELD_STATUSES, "status")
    return store.list_rows("land_fields", "code", {"status": checked})


def set_field_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    checked = specs.require_choice(status, specs.FIELD_STATUSES, "status")
    with store.transaction():
        field = get_field(store, code)
        store.execute("UPDATE land_fields SET status = ? WHERE code = ?", (checked, field["code"]))
        store.audit(actor, "status", "land_field", str(field["code"]), checked)
    return get_field(store, code)


def _loading_since(store: Store, field_code: str, applied_on: str) -> dict[str, Any]:
    """Nutrient loading in the twelve months before a date (exclusive)."""
    return store.query_one_required(
        "SELECT COUNT(*) AS applications,"
        " COALESCE(SUM(dry_tonnes), 0) AS dry_tonnes,"
        " COALESCE(SUM(dry_tonnes * 1000 * nitrogen_pct / 100.0), 0) AS nitrogen_kg,"
        " COALESCE(SUM(dry_tonnes * 1000 * phosphorus_pct / 100.0), 0) AS phosphorus_kg"
        " FROM field_applications WHERE field_code = ?"
        " AND applied_on > date(?, '-12 months') AND applied_on <= ?",
        (field_code, applied_on, applied_on),
    )
