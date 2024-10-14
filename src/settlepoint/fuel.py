"""Standby fuel tanks, level readings, deliveries and consumption.

A tank may serve one generator asset at its plant. Reserve is
the level autonomy is measured above, reorder the level that
triggers a delivery; both sit below capacity and reserve below
reorder, refused otherwise rather than silently reordered.
Deliveries are reconciled book-versus-dipped, consumption is
checked against the burn expected at the stated load, and
quality, autonomy and resilience live in ``fuel_resilience``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import assets, entities, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
TANK_REGISTRY = entities.Registry("fuel_tanks", "fuel tank", "fuel_tank")
TANK_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("maintenance", "out_of_service", "retired"),
    "maintenance": ("in_service", "out_of_service", "retired"),
    "out_of_service": ("in_service", "maintenance", "retired"),
    "retired": (),
}
_TANK_SELECT = (
    "SELECT t.*, (SELECT r.level_litres FROM fuel_readings r WHERE r.tank_code = t.code"
    " ORDER BY r.read_on DESC, r.code DESC LIMIT 1) AS latest_level_litres,"
    " (SELECT r.read_on FROM fuel_readings r WHERE r.tank_code = t.code"
    " ORDER BY r.read_on DESC, r.code DESC LIMIT 1) AS latest_read_on"
    " FROM fuel_tanks t"
)


def burn_at_load_litres_per_hour(tank: Row, load_pct: float) -> float:
    """Burn at a load: a quarter at idle, rising linearly to full."""
    load = specs.require_positive_at_most(load_pct, "load_pct", 110.0)
    return float(tank["full_load_burn_litres_per_hour"]) * (0.25 + 0.75 * load / 100.0)


def _dress_tank(row: Row) -> Row:
    level = row["latest_level_litres"]
    capacity = float(row["capacity_litres"])
    pct = ranking.pct(float(level), capacity, 2) if level is not None else None
    row["level_pct_of_capacity"] = pct
    row["below_reserve"] = level is not None and float(level) <= float(row["reserve_litres"])
    row["below_reorder"] = level is not None and float(level) <= float(row["reorder_litres"])
    return row


def create_tank(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    tank_name: str,
    fuel_kind: str,
    capacity_litres: float,
    reserve_litres: float,
    reorder_litres: float,
    full_load_burn_litres_per_hour: float,
    rated_load_kw: float,
    *,
    asset_code: str | None = None,
    unit_cost_cents_per_litre: int = 0,
) -> Row:
    """Create an in-service standby fuel tank at one plant."""
    capacity = specs.require_positive(capacity_litres, "capacity_litres")
    reserve = specs.require_non_negative(reserve_litres, "reserve_litres")
    reorder = specs.require_positive(reorder_litres, "reorder_litres")
    if reserve >= reorder:
        raise invalid("reserve_litres", "must be below reorder_litres")
    if reorder > capacity:
        raise invalid("reorder_litres", "must not exceed capacity_litres")
    values = {
        "name": specs.require_text(tank_name, "name"),
        "fuel_kind": specs.require_choice(fuel_kind, specs.FUEL_KINDS, "fuel_kind"),
        "capacity_litres": capacity,
        "reserve_litres": reserve,
        "reorder_litres": reorder,
        "full_load_burn_litres_per_hour": specs.require_positive(
            full_load_burn_litres_per_hour, "full_load_burn_litres_per_hour"
        ),
        "rated_load_kw": specs.require_positive(rated_load_kw, "rated_load_kw"),
        "unit_cost_cents_per_litre": specs.require_non_negative_int(
            unit_cost_cents_per_litre, "unit_cost_cents_per_litre"
        ),
        "status": "in_service",
    }

    def check(plant: Row) -> dict[str, Any]:
        if not asset_code:
            return {"asset_code": None}
        asset = assets.get_asset(store, asset_code)
        if asset["kind"] != "generator":
            raise invalid("asset", f"{asset['code']} is a {asset['kind']}, not a generator")
        if asset["plant_code"] != plant["code"]:
            raise invalid("asset", "belongs to a different plant")
        return {"asset_code": asset["code"]}

    return entities.create_plant_entity(
        store,
        require_actor(actor),
        TANK_REGISTRY,
        specs.require_code(code),
        plant_code,
        values,
        get_tank,
        check=check,
    )


def get_tank(store: Store, code: str) -> Row:
    row = store.query_one(_TANK_SELECT + " WHERE t.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("fuel tank", specs.require_code(code))
    return _dress_tank(row)


def list_tanks(store: Store, plant_code: str | None = None, status: str | None = None) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    wanted = specs.optional_choice(status, specs.FUEL_TANK_STATUSES, "status")
    rows = store.query_all(
        _TANK_SELECT + " WHERE (? IS NULL OR t.plant_code = ?) AND (? IS NULL OR t.status = ?)"
        " ORDER BY t.plant_code, t.code",
        (plant, plant, wanted, wanted),
    )
    return [_dress_tank(row) for row in rows]


def set_tank_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    return entities.set_status(
        store,
        require_actor(actor),
        TANK_REGISTRY,
        TANK_TRANSITIONS,
        specs.FUEL_TANK_STATUSES,
        get_tank,
        code,
        status,
    )


def require_usable_tank(store: Store, tank_code: str) -> Row:
    """Tank that may receive readings, deliveries or consumption."""
    tank = get_tank(store, tank_code)
    if tank["status"] == "retired":
        raise conflict(f"fuel tank {tank['code']} is retired")
    return tank


def insert_fuel_row(
    store: Store, actor: str, table: str, label: str, code: str, values: Row, detail: str
) -> None:
    """Duplicate-checked insert plus audit, shared by fuel records."""
    if store.exists(table, code):
        raise duplicate(label, code)
    stamped = {"code": code, **values, "created_at": specs.format_datetime(specs.now_utc())}
    store.insert_row(table, stamped)
    store.audit(actor, "record", "fuel_tank", str(values["tank_code"]), detail)


def _reading_verdict(row: Row) -> Row:
    level = float(row["level_litres"])
    problems = []
    if level <= float(row["reserve_litres"]):
        problems.append("below_reserve")
    elif level <= float(row["reorder_litres"]):
        problems.append("below_reorder")
    return {
        "level_pct_of_capacity": ranking.pct(level, float(row["capacity_litres"]), 2),
        "headroom_litres": round(float(row["capacity_litres"]) - level, 2),
        **entities.verdict_fields(problems, "healthy"),
    }


def record_reading(
    store: Store,
    actor: str | None,
    code: str,
    tank_code: str,
    read_on: str,
    level_litres: float,
    *,
    note: str = "",
) -> Row:
    """Record a dipped fuel level; above capacity is refused."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(read_on, "read_on").isoformat()
    level = specs.require_non_negative(level_litres, "level_litres")
    with store.transaction():
        tank = require_usable_tank(store, tank_code)
        if level > float(tank["capacity_litres"]):
            raise invalid("level_litres", "cannot exceed tank capacity")
        values = {
            "tank_code": tank["code"],
            "read_on": day,
            "level_litres": level,
            "note": specs.optional_text(note, "note"),
        }
        insert_fuel_row(
            store, actor, "fuel_readings", "fuel reading", code, values, f"{day} {level:g}L"
        )
    return next(r for r in list_readings(store, str(tank["code"])) if r["code"] == code)


def list_readings(
    store: Store, tank_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    tank = specs.optional_code(tank_code, "tank")
    rows = store.query_all(
        "SELECT r.*, t.plant_code, t.capacity_litres, t.reserve_litres, t.reorder_litres"
        " FROM fuel_readings r JOIN fuel_tanks t ON t.code = r.tank_code"
        " WHERE (? IS NULL OR r.tank_code = ?)"
        " AND (? IS NULL OR r.read_on >= ?) AND (? IS NULL OR r.read_on <= ?)"
        " ORDER BY r.read_on, r.code",
        (tank, tank, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_reading_verdict(row)} for row in rows]


def delivery_verdict(row: Row) -> Row:
    """Book-versus-dipped reconciliation for one delivery."""
    invoiced = float(row["invoiced_litres"])
    gain = float(row["dipped_after_litres"]) - float(row["dipped_before_litres"])
    variance = gain - invoiced
    variance_pct = ranking.pct(variance, invoiced, 2)
    problems = []
    if variance_pct is not None and variance_pct < -2:
        problems.append("short_delivery")
    elif variance_pct is not None and variance_pct > 2:
        problems.append("over_delivery")
    return {
        "dipped_gain_litres": round(gain, 2),
        "variance_litres": round(variance, 2),
        "variance_pct": variance_pct,
        "cost_cents": round(invoiced * int(row["unit_cost_cents_per_litre"])),
        **entities.verdict_fields(problems, "reconciled"),
    }


def record_delivery(
    store: Store,
    actor: str | None,
    code: str,
    tank_code: str,
    delivered_on: str,
    invoiced_litres: float,
    dipped_before_litres: float,
    dipped_after_litres: float,
    unit_cost_cents_per_litre: int,
    *,
    supplier: str = "",
    note: str = "",
) -> Row:
    """Record a delivery with dipped levels either side of it."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    values: Row = {
        "delivered_on": specs.parse_date(delivered_on, "delivered_on").isoformat(),
        "invoiced_litres": specs.require_positive(invoiced_litres, "invoiced_litres"),
        "dipped_before_litres": specs.require_non_negative(
            dipped_before_litres, "dipped_before_litres"
        ),
        "dipped_after_litres": specs.require_positive(dipped_after_litres, "dipped_after_litres"),
        "unit_cost_cents_per_litre": specs.require_non_negative_int(
            unit_cost_cents_per_litre, "unit_cost_cents_per_litre"
        ),
        "supplier": specs.optional_text(supplier, "supplier", max_length=200),
        "note": specs.optional_text(note, "note"),
    }
    if float(values["dipped_after_litres"]) <= float(values["dipped_before_litres"]):
        raise invalid("dipped_after_litres", "must exceed dipped_before_litres")
    with store.transaction():
        tank = require_usable_tank(store, tank_code)
        if float(values["dipped_after_litres"]) > float(tank["capacity_litres"]):
            raise invalid("dipped_after_litres", "cannot exceed tank capacity")
        detail = f"{values['delivered_on']} {values['invoiced_litres']:g}L"
        insert_fuel_row(
            store,
            actor,
            "fuel_deliveries",
            "fuel delivery",
            code,
            {"tank_code": tank["code"], **values},
            detail,
        )
    return next(d for d in list_deliveries(store, str(tank["code"])) if d["code"] == code)


def list_deliveries(
    store: Store, tank_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    tank = specs.optional_code(tank_code, "tank")
    rows = store.query_all(
        "SELECT d.*, t.plant_code FROM fuel_deliveries d"
        " JOIN fuel_tanks t ON t.code = d.tank_code"
        " WHERE (? IS NULL OR d.tank_code = ?)"
        " AND (? IS NULL OR d.delivered_on >= ?) AND (? IS NULL OR d.delivered_on <= ?)"
        " ORDER BY d.delivered_on, d.code",
        (tank, tank, *specs.optional_date_range(since, until)),
    )
    return [{**row, **delivery_verdict(row)} for row in rows]
