"""Storm-tank storage, emptying rules and spill accounting.

A storm tank only protects the receiving water if it is empty
when the next storm arrives. Fills, empties and spills are
recorded against the tank's own level accounting: a fill cannot
take the level past capacity (the excess is a spill, named as
one), an empty cannot remove more than is stored, and every
fill starts an emptying deadline the readiness report checks.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("out_of_service", "maintenance"),
    "out_of_service": ("in_service", "maintenance"),
    "maintenance": ("in_service", "out_of_service"),
}


def create_tank(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    capacity_m3: float,
    max_emptying_rate_m3h: float,
    *,
    surface_area_m2: float | None = None,
    empty_within_hours: float = 24.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    capacity = specs.require_positive(capacity_m3, "capacity_m3")
    rate = specs.require_positive(max_emptying_rate_m3h, "max_emptying_rate_m3h")
    area = (
        None
        if surface_area_m2 is None
        else specs.require_positive(surface_area_m2, "surface_area_m2")
    )
    deadline = specs.require_positive(empty_within_hours, "empty_within_hours")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("storm_tanks", code):
            raise duplicate("storm tank", code)
        store.execute(
            "INSERT INTO storm_tanks (code, plant_code, name, capacity_m3,"
            " surface_area_m2, max_emptying_rate_m3h, empty_within_hours,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                capacity,
                area,
                rate,
                deadline,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "storm_tank", code, str(plant["code"]))
    return get_tank(store, code)


def current_level(store: Store, tank_code: str) -> float:
    """Stored volume from the latest level-bearing event."""
    row = store.query_one(
        "SELECT level_after_m3 FROM storm_tank_events WHERE tank_code = ?"
        " ORDER BY started_at DESC, code DESC LIMIT 1",
        (tank_code,),
    )
    return float(row["level_after_m3"]) if row else 0.0


def get_tank(store: Store, code: str) -> dict[str, Any]:
    tank = store.fetch_code("storm_tanks", "storm tank", code)
    level = current_level(store, str(tank["code"]))
    return {
        **tank,
        "current_level_m3": level,
        "available_m3": round(float(tank["capacity_m3"]) - level, 1),
        "full_pct": ranking.pct(level, float(tank["capacity_m3"])),
    }


def list_tanks(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "storm_tanks", "plant_code, code", plant_code, status, specs.STORM_TANK_STATUSES
    )
    return [get_tank(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.STORM_TANK_STATUSES, "status")
    with store.transaction():
        tank = store.fetch_code("storm_tanks", "storm tank", code)
        specs.require_transition("storm tank", TRANSITIONS, str(tank["status"]), target)
        if target != "in_service" and current_level(store, str(tank["code"])) > 0:
            raise conflict("tank still holds stored flow; empty it before taking it out")
        store.execute("UPDATE storm_tanks SET status = ? WHERE code = ?", (target, tank["code"]))
        store.audit(actor, "status", "storm_tank", str(tank["code"]), target)
    return get_tank(store, str(tank["code"]))


def _level_after(kind: str, level: float, volume: float, capacity: float) -> float:
    if kind == "fill":
        if level + volume > capacity:
            raise invalid(
                "volume_m3", "fill exceeds remaining capacity; record the excess as a spill"
            )
        return level + volume
    if kind in ("empty", "spill"):
        if volume > level:
            raise invalid("volume_m3", f"cannot {kind} more than the stored volume")
        return level - volume
    return level


def record_event(
    store: Store,
    actor: str | None,
    code: str,
    tank_code: str,
    kind: str,
    started_at: str,
    *,
    ended_at: str | None = None,
    volume_m3: float = 0.0,
    rainfall_mm: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.STORM_TANK_EVENT_KINDS, "kind")
    start = specs.parse_datetime(started_at, "started_at")
    end = specs.parse_datetime(ended_at, "ended_at") if ended_at else None
    if end is not None and end < start:
        raise invalid("ended_at", "must not precede started_at")
    volume = specs.require_non_negative(volume_m3, "volume_m3")
    if kind in ("fill", "empty", "spill") and volume == 0:
        raise invalid("volume_m3", f"a {kind} event must move a positive volume")
    rain = None if rainfall_mm is None else specs.require_non_negative(rainfall_mm, "rainfall_mm")
    with store.transaction():
        tank = store.fetch_code("storm_tanks", "storm tank", tank_code)
        if kind == "fill" and tank["status"] != "in_service":
            raise conflict(f"tank is {tank['status']}; it cannot accept storm flow")
        if store.exists("storm_tank_events", code):
            raise duplicate("storm tank event", code)
        level = current_level(store, str(tank["code"]))
        after = _level_after(kind, level, volume, float(tank["capacity_m3"]))
        store.execute(
            "INSERT INTO storm_tank_events (code, tank_code, kind, started_at,"
            " ended_at, volume_m3, level_before_m3, level_after_m3, rainfall_mm,"
            " note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                tank["code"],
                kind,
                specs.format_datetime(start),
                specs.format_datetime(end) if end else None,
                volume,
                level,
                after,
                rain,
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "storm_tank_event", code, kind)
    return store.fetch_code("storm_tank_events", "storm tank event", code)


def list_events(
    store: Store, tank_code: str | None = None, kind: str | None = None
) -> list[dict[str, Any]]:
    tank = specs.optional_code(tank_code, "tank")
    event_kind = specs.optional_choice(kind, specs.STORM_TANK_EVENT_KINDS, "kind")
    return store.query_all(
        "SELECT * FROM storm_tank_events"
        " WHERE (? IS NULL OR tank_code = ?) AND (? IS NULL OR kind = ?)"
        " ORDER BY started_at DESC, code",
        (tank, tank, event_kind, event_kind),
    )


def tank_summary(store: Store, tank_code: str) -> dict[str, Any]:
    """Fill/spill history, emptying performance and current state."""
    tank = get_tank(store, tank_code)
    events = list(reversed(list_events(store, str(tank["code"]))))
    fills = [event for event in events if event["kind"] == "fill"]
    spills = [event for event in events if event["kind"] == "spill"]
    empties = [event for event in events if event["kind"] == "empty"]
    emptying_hours: list[float] = []
    for fill in fills:
        fill_end = specs.parse_datetime(str(fill["ended_at"] or fill["started_at"]), "ended_at")
        later = [
            event
            for event in empties
            if specs.parse_datetime(str(event["started_at"]), "started_at") >= fill_end
            and float(event["level_after_m3"]) == 0
        ]
        if later:
            done = specs.parse_datetime(str(later[0]["ended_at"] or later[0]["started_at"]), "x")
            emptying_hours.append((done - fill_end).total_seconds() / 3600.0)
    deadline = float(tank["empty_within_hours"])
    return {
        "tank_code": tank["code"],
        "plant_code": tank["plant_code"],
        "status": tank["status"],
        "capacity_m3": tank["capacity_m3"],
        "current_level_m3": tank["current_level_m3"],
        "available_m3": tank["available_m3"],
        "fills": len(fills),
        "filled_m3": ranking.total(fills, "volume_m3", 1),
        "spills": len(spills),
        "spilled_m3": ranking.total(spills, "volume_m3", 1),
        "empties": len(empties),
        "mean_emptying_hours": ranking.mean(emptying_hours, 1),
        "emptying_deadline_hours": deadline,
        "late_emptyings": sum(1 for hours in emptying_hours if hours > deadline),
        "partial": not events,
    }


def readiness(store: Store, plant_code: str, as_of: str | None = None) -> dict[str, Any]:
    """Available storage and tanks past their emptying deadline."""
    plant = plants.get_plant(store, plant_code)
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    tanks = list_tanks(store, str(plant["code"]))
    overdue: list[dict[str, Any]] = []
    for tank in tanks:
        if float(tank["current_level_m3"]) <= 0:
            continue
        fills = list_events(store, str(tank["code"]), "fill")
        if not fills:
            continue
        last_fill = fills[0]
        fill_end = specs.parse_datetime(
            str(last_fill["ended_at"] or last_fill["started_at"]), "ended_at"
        )
        due = fill_end + timedelta(hours=float(tank["empty_within_hours"]))
        if moment > due:
            overdue.append(
                {
                    "tank_code": tank["code"],
                    "level_m3": tank["current_level_m3"],
                    "empty_due_at": specs.format_datetime(due),
                    "hours_overdue": round((moment - due).total_seconds() / 3600.0, 1),
                }
            )
    in_service = [tank for tank in tanks if tank["status"] == "in_service"]
    return {
        "plant_code": plant["code"],
        "as_of": specs.format_datetime(moment),
        "tanks": len(tanks),
        "in_service_tanks": len(in_service),
        "total_capacity_m3": ranking.total(in_service, "capacity_m3", 1),
        "available_m3": ranking.total(in_service, "available_m3", 1),
        "stored_m3": ranking.total(in_service, "current_level_m3", 1),
        "overdue_emptying": overdue,
        "ready": not overdue and bool(in_service),
        "partial": not tanks,
    }


def emptying_plan(store: Store, tank_code: str, available_rate_m3h: float) -> dict[str, Any]:
    """Hours to empty at a stated rate, capped by the tank limit."""
    tank = get_tank(store, tank_code)
    rate = specs.require_positive(available_rate_m3h, "available_rate_m3h")
    capped = min(rate, float(tank["max_emptying_rate_m3h"]))
    level = float(tank["current_level_m3"])
    return {
        "tank_code": tank["code"],
        "level_m3": level,
        "requested_rate_m3h": rate,
        "rate_used_m3h": capped,
        "rate_capped": capped < rate,
        "hours_to_empty": round(level / capped, 2) if level else 0.0,
        "within_deadline": level / capped <= float(tank["empty_within_hours"]) if level else True,
        "empty_within_hours": tank["empty_within_hours"],
    }


def storm_capacity_check(
    store: Store, plant_code: str, forecast_runoff_m3: float
) -> dict[str, Any]:
    """Whether available storm storage covers a forecast runoff."""
    runoff = specs.require_non_negative(forecast_runoff_m3, "forecast_runoff_m3")
    state = readiness(store, plant_code)
    available = float(state["available_m3"])
    return {
        "plant_code": state["plant_code"],
        "forecast_runoff_m3": runoff,
        "available_m3": available,
        "headroom_m3": round(available - runoff, 1),
        "covers_forecast": available >= runoff,
        "overdue_emptying": state["overdue_emptying"],
        "partial": state["partial"],
    }
