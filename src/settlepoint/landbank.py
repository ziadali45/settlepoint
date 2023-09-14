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

from settlepoint import sludge, specs
from settlepoint.errors import conflict, duplicate, invalid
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


def _headroom(field: dict[str, Any], loading: dict[str, Any]) -> dict[str, Any]:
    area = float(field["area_ha"])
    nitrogen_used = float(loading["nitrogen_kg"]) / area
    phosphorus_used = float(loading["phosphorus_kg"]) / area
    return {
        "nitrogen_kg_ha": round(nitrogen_used, 2),
        "phosphorus_kg_ha": round(phosphorus_used, 2),
        "nitrogen_headroom_kg_ha": round(float(field["nitrogen_limit_kg_ha"]) - nitrogen_used, 2),
        "phosphorus_headroom_kg_ha": round(
            float(field["phosphorus_limit_kg_ha"]) - phosphorus_used, 2
        ),
    }


def apply_to_field(
    store: Store,
    actor: str | None,
    code: str,
    field_code: str,
    sludge_batch_code: str,
    applied_on: str,
    *,
    dry_tonnes: float | None = None,
    nitrogen_pct: float = 4.0,
    phosphorus_pct: float = 2.0,
) -> dict[str, Any]:
    """Spread a sludge batch on a field, refusing ceiling breaches."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(applied_on, "applied_on").isoformat()
    for value, field_name in ((nitrogen_pct, "nitrogen_pct"), (phosphorus_pct, "phosphorus_pct")):
        if value < 0 or value > 100:
            raise invalid(field_name, "must be between 0 and 100")
    with store.transaction():
        field = get_field(store, field_code)
        if field["status"] != "available":
            raise conflict(f"field {field['code']} is {field['status']}, not available")
        batch = sludge.get_sludge_batch(store, sludge_batch_code)
        tonnes = (
            specs.require_positive(dry_tonnes, "dry_tonnes")
            if dry_tonnes is not None
            else float(batch["dry_tonnes"])
        )
        if store.exists("field_applications", code):
            raise duplicate("field application", code)
        loading = _loading_since(store, str(field["code"]), day)
        area = float(field["area_ha"])
        nitrogen_after = (
            float(loading["nitrogen_kg"]) + tonnes * 1000.0 * nitrogen_pct / 100.0
        ) / area
        phosphorus_after = (
            float(loading["phosphorus_kg"]) + tonnes * 1000.0 * phosphorus_pct / 100.0
        ) / area
        if nitrogen_after > float(field["nitrogen_limit_kg_ha"]):
            raise conflict(
                f"nitrogen loading would reach {nitrogen_after:.1f} kg/ha,"
                f" above the {float(field['nitrogen_limit_kg_ha']):g} kg/ha ceiling"
                f" for field {field['code']}"
            )
        if phosphorus_after > float(field["phosphorus_limit_kg_ha"]):
            raise conflict(
                f"phosphorus loading would reach {phosphorus_after:.1f} kg/ha,"
                f" above the {float(field['phosphorus_limit_kg_ha']):g} kg/ha ceiling"
                f" for field {field['code']}"
            )
        store.execute(
            "INSERT INTO field_applications (code, field_code, sludge_batch_code,"
            " applied_on, dry_tonnes, nitrogen_pct, phosphorus_pct, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                field["code"],
                batch["code"],
                day,
                tonnes,
                nitrogen_pct,
                phosphorus_pct,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "apply", "land_field", str(field["code"]), f"{tonnes:g} dry t on {day}")
    return store.fetch_code("field_applications", "field application", code)


def list_applications(store: Store, field_code: str | None = None) -> list[dict[str, Any]]:
    field = specs.optional_code(field_code, "field")
    return store.list_rows("field_applications", "applied_on DESC, code", {"field_code": field})


def landbank_summary(store: Store, as_of: str | None = None) -> dict[str, Any]:
    """Rolling twelve-month loading and headroom for every field."""
    reference = specs.as_of_day(as_of).isoformat()
    fields = []
    for field in list_fields(store):
        loading = _loading_since(store, str(field["code"]), reference)
        headroom = _headroom(field, loading)
        fields.append(
            {
                **field,
                "applications_12m": int(loading["applications"]),
                "dry_tonnes_12m": round(float(loading["dry_tonnes"]), 2),
                **headroom,
                "near_ceiling": bool(
                    headroom["nitrogen_headroom_kg_ha"] < 0.2 * float(field["nitrogen_limit_kg_ha"])
                    or headroom["phosphorus_headroom_kg_ha"]
                    < 0.2 * float(field["phosphorus_limit_kg_ha"])
                ),
            }
        )
    available = [f for f in fields if f["status"] == "available"]
    return {
        "as_of": reference,
        "fields": fields,
        "available_fields": len(available),
        "available_area_ha": round(sum(float(f["area_ha"]) for f in available), 2),
        "near_ceiling_fields": [f["code"] for f in fields if f["near_ceiling"]],
        "partial": not fields,
    }
