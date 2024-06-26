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


def _verdict(row: dict[str, Any], recoverable_kwh: float | None) -> dict[str, Any]:
    recovered = sum(float(row[key]) for key in ("jacket_kwh", "exhaust_kwh", "effluent_kwh"))
    demand = sum(
        float(row[key]) for key in ("sludge_demand_kwh", "building_demand_kwh", "other_demand_kwh")
    )
    useful = min(recovered, demand)
    surplus = max(recovered - demand, 0.0)
    shortfall = max(demand - recovered, 0.0)
    boiler = float(row["boiler_heat_kwh"])
    effectiveness = ranking.pct(useful, demand)
    problems = []
    if shortfall - boiler > 0:
        problems.append("unmet_heat")
    if demand and 100.0 * boiler / demand > BOILER_DEPENDENCE_PCT:
        problems.append("boiler_dependent")
    if recovered and 100.0 * surplus / recovered > SURPLUS_DUMP_PCT:
        problems.append("surplus_dumped")
    if effectiveness is not None and effectiveness < EFFECTIVENESS_FLOOR_PCT:
        problems.append("low_effectiveness")
    return {
        **row,
        "recovered_kwh": round(recovered, 1),
        "demand_kwh": round(demand, 1),
        "useful_kwh": round(useful, 1),
        "surplus_kwh": round(surplus, 1),
        "boiler_topup_needed_kwh": round(shortfall, 1),
        "boiler_fuel_kwh": round(boiler / (float(row["boiler_efficiency_pct"]) / 100.0), 1),
        "unmet_kwh": round(max(shortfall - boiler, 0.0), 1),
        "effectiveness_pct": effectiveness,
        "recoverable_capacity_kwh": round(recoverable_kwh, 1)
        if recoverable_kwh is not None
        else None,
        "problems": problems,
        "balanced": not problems,
        "partial": recoverable_kwh is None,
    }


def _recoverable_kwh(store: Store, plant_code: str) -> float | None:
    row = store.query_one_required(
        "SELECT COUNT(*) AS sources,"
        " COALESCE(SUM(capacity_kw * recovery_efficiency_pct / 100.0), 0) AS kw"
        " FROM heat_sources WHERE plant_code = ? AND status = 'in_service'",
        (plant_code,),
    )
    return float(row["kw"]) * 24.0 if int(row["sources"]) else None


def record_day(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    ambient_temp_c: float,
    *,
    jacket_kwh: float = 0.0,
    exhaust_kwh: float = 0.0,
    effluent_kwh: float = 0.0,
    sludge_demand_kwh: float = 0.0,
    building_demand_kwh: float = 0.0,
    other_demand_kwh: float = 0.0,
    boiler_heat_kwh: float = 0.0,
    boiler_efficiency_pct: float = 85.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    if not -30.0 <= ambient_temp_c <= 50.0:
        raise invalid("ambient_temp_c", "must be between -30 and 50")
    amounts = specs.optional_non_negative(
        {
            "jacket_kwh": jacket_kwh,
            "exhaust_kwh": exhaust_kwh,
            "effluent_kwh": effluent_kwh,
            "sludge_demand_kwh": sludge_demand_kwh,
            "building_demand_kwh": building_demand_kwh,
            "other_demand_kwh": other_demand_kwh,
            "boiler_heat_kwh": boiler_heat_kwh,
        }
    )
    efficiency = specs.require_positive(boiler_efficiency_pct, "boiler_efficiency_pct")
    if efficiency > 100.0:
        raise invalid("boiler_efficiency_pct", "must not exceed 100")
    recovered = sum(
        float(amounts[key] or 0.0) for key in ("jacket_kwh", "exhaust_kwh", "effluent_kwh")
    )
    demand = sum(
        float(amounts[key] or 0.0)
        for key in ("sludge_demand_kwh", "building_demand_kwh", "other_demand_kwh")
    )
    if float(amounts["boiler_heat_kwh"] or 0.0) > demand:
        raise invalid("boiler_heat_kwh", "boiler heat exceeds the day's heat demand")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        capacity = _recoverable_kwh(store, str(plant["code"]))
        if capacity is not None and recovered > capacity:
            raise invalid("jacket_kwh", "recovered heat exceeds installed recoverable capacity")
        values: dict[str, Any] = {
            "ambient_temp_c": ambient_temp_c,
            **amounts,
            "boiler_efficiency_pct": efficiency,
        }
        store.insert_daily("heat_days", "heat day", str(plant["code"]), "read_on", day, values)
        store.audit(
            actor,
            "record",
            "heat_recovery",
            str(plant["code"]),
            f"{day} recovered={recovered:g} kWh demand={demand:g} kWh",
        )
    row = store.query_one_required(
        "SELECT * FROM heat_days WHERE plant_code = ? AND read_on = ?", (plant["code"], day)
    )
    return _verdict(row, capacity)


def list_days(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_daily("heat_days", plant_code, since, until)
    capacities = {
        str(row["plant_code"]): float(row["kw"]) * 24.0
        for row in store.query_all(
            "SELECT plant_code,"
            " SUM(capacity_kw * recovery_efficiency_pct / 100.0) AS kw"
            " FROM heat_sources WHERE status = 'in_service' GROUP BY plant_code"
        )
    }
    return [_verdict(row, capacities.get(str(row["plant_code"]))) for row in rows]
