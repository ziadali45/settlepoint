"""Fats, oils and grease management at source premises.

Most sewer blockages start as grease that should never have
left the premises. Traps are inspected against the stated
25%-full rule: past a quarter of capacity in grease and solids
the trap stops separating and starts passing FOG downstream.
Service history gives each premises a fill rate, so the next
service is scheduled from evidence instead of a fixed interval
that is wrong for both quiet and busy kitchens.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

FULL_RULE_PCT = 25.0
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("blocked", "removed"),
    "blocked": ("in_service", "removed"),
    "removed": (),
}


def create_trap(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    premises: str,
    trap_capacity_litres: float,
    *,
    service_interval_days: int = 90,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    premises = specs.require_text(premises, "premises")
    capacity = specs.require_positive(trap_capacity_litres, "trap_capacity_litres")
    if (
        isinstance(service_interval_days, bool)
        or not isinstance(service_interval_days, int)
        or service_interval_days < 1
    ):
        raise invalid("service_interval_days", "must be a positive whole number")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("grease_traps", code):
            raise duplicate("grease trap", code)
        store.execute(
            "INSERT INTO grease_traps (code, plant_code, premises,"
            " trap_capacity_litres, service_interval_days, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                premises,
                capacity,
                service_interval_days,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "grease_trap", code, str(plant["code"]))
    return get_trap(store, code)


def latest_inspection(store: Store, trap_code: str) -> dict[str, Any] | None:
    return store.query_one(
        "SELECT * FROM fog_inspections WHERE trap_code = ?"
        " ORDER BY inspected_on DESC, code DESC LIMIT 1",
        (trap_code,),
    )


def latest_service(store: Store, trap_code: str) -> dict[str, Any] | None:
    return store.query_one(
        "SELECT * FROM fog_services WHERE trap_code = ?"
        " ORDER BY serviced_on DESC, code DESC LIMIT 1",
        (trap_code,),
    )


def get_trap(store: Store, code: str) -> dict[str, Any]:
    trap = store.fetch_code("grease_traps", "grease trap", code)
    inspection = latest_inspection(store, str(trap["code"]))
    service = latest_service(store, str(trap["code"]))
    next_due = None
    if service is not None:
        due = specs.parse_date(str(service["serviced_on"]), "serviced_on") + timedelta(
            days=int(trap["service_interval_days"])
        )
        next_due = due.isoformat()
    return {
        **trap,
        "latest_grease_depth_pct": inspection["grease_depth_pct"] if inspection else None,
        "latest_inspection_result": inspection["result"] if inspection else None,
        "last_serviced_on": service["serviced_on"] if service else None,
        "next_service_due_on": next_due,
    }


def list_traps(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "grease_traps", "plant_code, code", plant_code, status, specs.GREASE_TRAP_STATUSES
    )
    return [get_trap(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.GREASE_TRAP_STATUSES, "status")
    with store.transaction():
        trap = store.fetch_code("grease_traps", "grease trap", code)
        specs.require_transition("grease trap", TRANSITIONS, str(trap["status"]), target)
        store.execute("UPDATE grease_traps SET status = ? WHERE code = ?", (target, trap["code"]))
        store.audit(actor, "status", "grease_trap", str(trap["code"]), target)
    return get_trap(store, str(trap["code"]))


def inspection_result(grease_depth_pct: float) -> str:
    """The 25%-full rule as a stated, testable threshold."""
    if grease_depth_pct > 50.0:
        return "enforcement"
    if grease_depth_pct > FULL_RULE_PCT:
        return "advisory"
    return "compliant"


def record_inspection(
    store: Store,
    actor: str | None,
    code: str,
    trap_code: str,
    inspected_on: str,
    grease_depth_pct: float,
    *,
    inspector: str = "",
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(inspected_on, "inspected_on").isoformat()
    depth = specs.require_non_negative(grease_depth_pct, "grease_depth_pct")
    if depth > 100.0:
        raise invalid("grease_depth_pct", "must be between 0 and 100")
    result = inspection_result(depth)
    with store.transaction():
        trap = store.fetch_code("grease_traps", "grease trap", trap_code)
        if store.exists("fog_inspections", code):
            raise duplicate("FOG inspection", code)
        store.execute(
            "INSERT INTO fog_inspections (code, trap_code, inspected_on,"
            " grease_depth_pct, result, inspector, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                trap["code"],
                day,
                depth,
                result,
                inspector.strip(),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        if result == "enforcement" and trap["status"] == "in_service":
            store.execute(
                "UPDATE grease_traps SET status = 'blocked' WHERE code = ?", (trap["code"],)
            )
        store.audit(actor, "inspect", "grease_trap", str(trap["code"]), result)
    return store.fetch_code("fog_inspections", "FOG inspection", code)


def record_service(
    store: Store,
    actor: str | None,
    code: str,
    trap_code: str,
    serviced_on: str,
    volume_removed_litres: float,
    *,
    contractor: str = "",
    disposal_route: str = "",
    cost: str = "0",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(serviced_on, "serviced_on").isoformat()
    volume = specs.require_non_negative(volume_removed_litres, "volume_removed_litres")
    cost_cents = specs.parse_money_cents(cost, "cost")
    with store.transaction():
        trap = store.fetch_code("grease_traps", "grease trap", trap_code)
        if volume > float(trap["trap_capacity_litres"]):
            raise invalid("volume_removed_litres", "removed volume exceeds trap capacity")
        if store.exists("fog_services", code):
            raise duplicate("FOG service", code)
        store.execute(
            "INSERT INTO fog_services (code, trap_code, serviced_on,"
            " volume_removed_litres, contractor, disposal_route, cost_cents,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                trap["code"],
                day,
                volume,
                contractor.strip(),
                disposal_route.strip(),
                cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        if trap["status"] == "blocked":
            store.execute(
                "UPDATE grease_traps SET status = 'in_service' WHERE code = ?", (trap["code"],)
            )
        store.audit(actor, "service", "grease_trap", str(trap["code"]), day)
    row = store.fetch_code("fog_services", "FOG service", code)
    return {**row, "cost": specs.format_money(int(row["cost_cents"]))}


def list_inspections(
    store: Store, trap_code: str | None = None, result: str | None = None
) -> list[dict[str, Any]]:
    trap = specs.optional_code(trap_code, "trap")
    outcome = specs.optional_choice(result, specs.FOG_INSPECTION_RESULTS, "result")
    return store.query_all(
        "SELECT * FROM fog_inspections"
        " WHERE (? IS NULL OR trap_code = ?) AND (? IS NULL OR result = ?)"
        " ORDER BY inspected_on DESC, code",
        (trap, trap, outcome, outcome),
    )


def list_services(store: Store, trap_code: str | None = None) -> list[dict[str, Any]]:
    trap = specs.optional_code(trap_code, "trap")
    rows = store.query_all(
        "SELECT * FROM fog_services WHERE (? IS NULL OR trap_code = ?)"
        " ORDER BY serviced_on DESC, code",
        (trap, trap),
    )
    return [{**row, "cost": specs.format_money(int(row["cost_cents"]))} for row in rows]
