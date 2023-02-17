"""Equipment assets: pumps, blowers, sensors and their service state."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, invalid_transition, not_found
from settlepoint.plants import get_plant, get_unit
from settlepoint.store import Store, require_actor

_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("degraded", "failed", "retired"),
    "degraded": ("operational", "failed", "retired"),
    "failed": ("operational", "retired"),
    "retired": (),
}


def create_asset(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    *,
    unit_code: str | None = None,
    criticality: str = "medium",
    installed_on: str | None = None,
    next_service_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.ASSET_KINDS, "kind")
    criticality = specs.require_choice(criticality, specs.CRITICALITIES, "criticality")
    installed = specs.parse_date(installed_on, "installed_on") if installed_on else None
    service = specs.parse_date(next_service_on, "next_service_on") if next_service_on else None
    if installed and service and service < installed:
        raise invalid("next_service_on", "must not precede installed_on")
    with store.transaction():
        plant = get_plant(store, plant_code)
        unit = get_unit(store, unit_code) if unit_code else None
        if unit is not None and unit["plant_code"] != plant["code"]:
            raise invalid("unit", "belongs to a different plant")
        if store.exists("assets", code):
            raise duplicate("asset", code)
        store.execute(
            "INSERT INTO assets (code, plant_code, unit_code, name, kind, criticality,"
            " status, installed_on, next_service_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'operational', ?, ?, ?)",
            (
                code,
                plant["code"],
                unit["code"] if unit else None,
                name,
                kind,
                criticality,
                installed.isoformat() if installed else None,
                service.isoformat() if service else None,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "asset", code, f"plant={plant['code']}")
    return get_asset(store, code)


def get_asset(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM assets WHERE code = ?", (code,))
    if row is None:
        raise not_found("asset", code)
    return row


def list_assets(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    criticality: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.ASSET_STATUSES, "status")
    if criticality is not None:
        criticality = specs.require_choice(criticality, specs.CRITICALITIES, "criticality")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM assets WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?) AND (? IS NULL OR criticality = ?)"
        " ORDER BY plant_code, code",
        (plant, plant, status, status, criticality, criticality),
    )


def set_asset_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.ASSET_STATUSES, "status")
    with store.transaction():
        asset = get_asset(store, code)
        current = str(asset["status"])
        if status != current and status not in _TRANSITIONS[current]:
            raise invalid_transition("asset", current, status)
        store.execute("UPDATE assets SET status = ? WHERE code = ?", (status, asset["code"]))
        store.audit(actor, "status", "asset", str(asset["code"]), f"{current}->{status}")
    return get_asset(store, code)


def record_service(
    store: Store, actor: str | None, code: str, next_service_on: str
) -> dict[str, Any]:
    """Mark an asset serviced and schedule the next service date."""
    actor = require_actor(actor)
    service = specs.parse_date(next_service_on, "next_service_on")
    with store.transaction():
        asset = get_asset(store, code)
        if asset["status"] == "retired":
            raise invalid_transition("asset", "retired", "serviced")
        store.execute(
            "UPDATE assets SET next_service_on = ?,"
            " status = CASE WHEN status = 'failed' THEN 'operational' ELSE status END"
            " WHERE code = ?",
            (service.isoformat(), asset["code"]),
        )
        store.audit(actor, "service", "asset", str(asset["code"]), service.isoformat())
    return get_asset(store, code)


def service_due(store: Store, as_of: str | None = None) -> list[dict[str, Any]]:
    """Non-retired assets whose service date has arrived, most overdue first."""
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    return store.query_all(
        "SELECT *, CAST(julianday(?) - julianday(next_service_on) AS INTEGER)"
        "   AS days_overdue"
        " FROM assets WHERE status != 'retired' AND next_service_on IS NOT NULL"
        "   AND next_service_on <= ?"
        " ORDER BY days_overdue DESC, code",
        (day.isoformat(), day.isoformat()),
    )


def asset_health(store: Store, plant_code: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT status, criticality, COUNT(*) AS n FROM assets"
        " WHERE plant_code = ? GROUP BY status, criticality",
        (plant["code"],),
    )
    by_status: dict[str, int] = {}
    critical_failed = 0
    total = 0
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + int(row["n"])
        total += int(row["n"])
        if row["status"] == "failed" and row["criticality"] in ("high", "critical"):
            critical_failed += int(row["n"])
    return {
        "plant_code": plant["code"],
        "total": total,
        "by_status": by_status,
        "high_criticality_failed": critical_failed,
    }
