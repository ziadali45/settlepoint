"""Digester heat recovery: sources, sinks and the daily balance.

Recovered CHP jacket and exhaust heat is only worth what a sink
can absorb that day: sludge feed heating first, buildings next,
the boiler making up whatever is left. This module registers
the sources and sinks, then judges each day's balance —
recovered, useful, dumped, boiler top-up and unmet heat —
refusing recovered totals beyond the installed recoverable
capacity when sources are registered.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

SOURCE_KINDS = ("jacket", "exhaust", "effluent", "other")
SINK_KINDS = ("sludge_feed", "building", "digester", "other")
SOURCE_STATUSES = ("in_service", "standby", "out_of_service")
SINK_STATUSES = ("active", "isolated", "removed")
SOURCE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "out_of_service"),
    "standby": ("in_service", "out_of_service"),
    "out_of_service": ("standby",),
}
SINK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("isolated", "removed"),
    "isolated": ("active", "removed"),
    "removed": (),
}
BOILER_DEPENDENCE_PCT = 40.0
SURPLUS_DUMP_PCT = 20.0
EFFECTIVENESS_FLOOR_PCT = 50.0


def _register(store: Store, actor: str, table: str, label: str, values: dict[str, Any]) -> None:
    """Insert one registry row, audited, inside the caller's transaction."""
    if store.exists(table, str(values["code"])):
        raise duplicate(label, str(values["code"]))
    columns = list(values)
    store.execute(
        f"INSERT INTO {table} ({', '.join(columns)}, created_at)"
        f" VALUES ({', '.join('?' for _ in columns)}, ?)",
        (*values.values(), specs.format_datetime(specs.now_utc())),
    )
    store.audit(
        actor,
        "create",
        label.replace(" ", "_"),
        str(values["code"]),
        f"plant={values['plant_code']} kind={values['kind']}",
    )


def create_source(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    capacity_kw: float,
    efficiency_pct: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    efficiency = specs.require_positive(efficiency_pct, "recovery_efficiency_pct")
    if efficiency > 100.0:
        raise invalid("recovery_efficiency_pct", "must not exceed 100")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        _register(
            store,
            actor,
            "heat_sources",
            "heat source",
            {
                "code": code,
                "plant_code": plant["code"],
                "name": specs.require_text(name, "name"),
                "kind": specs.require_choice(kind, SOURCE_KINDS, "kind"),
                "capacity_kw": specs.require_positive(capacity_kw, "capacity_kw"),
                "recovery_efficiency_pct": efficiency,
                "status": "in_service",
            },
        )
    return get_source(store, code)


def _dress_source(row: dict[str, Any]) -> dict[str, Any]:
    recoverable = float(row["capacity_kw"]) * float(row["recovery_efficiency_pct"]) / 100.0
    return {**row, "recoverable_kw": round(recoverable, 2)}


def get_source(store: Store, code: str) -> dict[str, Any]:
    return _dress_source(store.fetch_code("heat_sources", "heat source", code))


def list_sources(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "heat_sources", "plant_code, code", plant_code, status, SOURCE_STATUSES
    )
    return [_dress_source(row) for row in rows]


def set_source_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    return ranking.set_entity_status(
        store,
        require_actor(actor),
        "heat_sources",
        "heat source",
        "heat_source",
        SOURCE_TRANSITIONS,
        SOURCE_STATUSES,
        get_source,
        code,
        status,
    )


def create_sink(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    demand_kw: float,
    priority: int = 3,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    if isinstance(priority, bool) or not isinstance(priority, int) or not 1 <= priority <= 5:
        raise invalid("priority", "must be a whole number between 1 and 5")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        _register(
            store,
            actor,
            "heat_sinks",
            "heat sink",
            {
                "code": code,
                "plant_code": plant["code"],
                "name": specs.require_text(name, "name"),
                "kind": specs.require_choice(kind, SINK_KINDS, "kind"),
                "demand_kw": specs.require_positive(demand_kw, "demand_kw"),
                "priority": priority,
                "status": "active",
            },
        )
    return get_sink(store, code)


def get_sink(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("heat_sinks", "heat sink", code)


def list_sinks(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_plant_status(
        "heat_sinks", "plant_code, priority, code", plant_code, status, SINK_STATUSES
    )


def set_sink_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    return ranking.set_entity_status(
        store,
        require_actor(actor),
        "heat_sinks",
        "heat sink",
        "heat_sink",
        SINK_TRANSITIONS,
        SINK_STATUSES,
        get_sink,
        code,
        status,
    )
