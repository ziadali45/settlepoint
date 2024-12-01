"""Pump-station energy optimisation.

Daily pump run logs stay in ``pumps``; this module owns the
station duty model: which pump assets can run duty or assist,
their efficiency curves, the tariff windows that price energy,
and optimisation runs that pick the cheapest feasible selection
and speed setpoint for a target flow and head. Hydraulic power
is rho*g*Q*H/efficiency with rho*g = 9.81 kN/m3, so a curve
point's efficiency fully determines predicted power; measured
curve power is kept only as a check against that prediction.
"""

from __future__ import annotations

from typing import Any

from settlepoint import assets, entities, specs
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
STATION_STATUSES = ("active", "suspended", "retired")
DUTY_ROLES = ("duty", "assist", "standby")
DUTY_STATUSES = ("active", "suspended", "retired")
STATION_TRANSITIONS = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
STATION_REGISTRY = entities.Registry("pump_stations", "pump station", "pump_station")
DUTY_REGISTRY = entities.Registry("pump_duty_points", "pump duty point", "pump_duty_point")
TARIFF_REGISTRY = entities.Registry("pump_tariff_windows", "pump tariff window", "pump_tariff")


def create_station(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    station_name: str,
    *,
    min_flow_m3h: float = 0.0,
    max_flow_m3h: float,
    wet_well_min_m: float = 0.0,
    wet_well_max_m: float,
    max_starts_per_hour: int = 6,
    static_head_m: float = 0.0,
) -> Row:
    """Register a pump station with its operating constraints."""
    low = specs.require_non_negative(min_flow_m3h, "min_flow_m3h")
    high = specs.require_positive(max_flow_m3h, "max_flow_m3h")
    if high <= low:
        raise invalid("max_flow_m3h", "must exceed min_flow_m3h")
    well_low = specs.require_non_negative(wet_well_min_m, "wet_well_min_m")
    well_high = specs.require_positive(wet_well_max_m, "wet_well_max_m")
    if well_high <= well_low:
        raise invalid("wet_well_max_m", "must exceed wet_well_min_m")
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        STATION_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(station_name, "name"),
            "status": "active",
            "min_flow_m3h": low,
            "max_flow_m3h": high,
            "wet_well_min_m": well_low,
            "wet_well_max_m": well_high,
            "max_starts_per_hour": specs.require_positive_int(
                max_starts_per_hour, "max_starts_per_hour"
            ),
            "static_head_m": specs.require_non_negative(static_head_m, "static_head_m"),
        },
        get_station,
    )


def get_station(store: Store, code: str) -> Row:
    station = store.fetch_code("pump_stations", "pump station", code)
    counts = store.query_one_required(
        "SELECT (SELECT COUNT(*) FROM pump_duty_points WHERE station_code = ?"
        " AND status = 'active') AS active_duty_points,"
        " (SELECT COUNT(*) FROM pump_tariff_windows WHERE station_code = ?)"
        " AS tariff_windows,"
        " (SELECT COUNT(*) FROM pump_optimisation_runs WHERE station_code = ?)"
        " AS optimisation_runs",
        (station["code"], station["code"], station["code"]),
    )
    return {**station, **{key: int(value) for key, value in counts.items()}}


def list_stations(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.optional_choice(status, STATION_STATUSES, "status")
    rows = store.query_all(
        "SELECT s.*, COUNT(DISTINCT d.code) AS duty_points,"
        " COUNT(DISTINCT t.code) AS tariff_windows,"
        " COUNT(DISTINCT r.code) AS optimisation_runs"
        " FROM pump_stations s"
        " LEFT JOIN pump_duty_points d ON d.station_code = s.code"
        " LEFT JOIN pump_tariff_windows t ON t.station_code = s.code"
        " LEFT JOIN pump_optimisation_runs r ON r.station_code = s.code"
        " WHERE (? IS NULL OR s.plant_code = ?) AND (? IS NULL OR s.status = ?)"
        " GROUP BY s.code ORDER BY s.plant_code, s.code",
        (plant, plant, checked, checked),
    )
    return [
        {
            **row,
            "duty_points": int(row["duty_points"]),
            "tariff_windows": int(row["tariff_windows"]),
            "optimisation_runs": int(row["optimisation_runs"]),
        }
        for row in rows
    ]


set_station_status = entities.status_setter(
    STATION_REGISTRY, STATION_TRANSITIONS, STATION_STATUSES, get_station
)


def create_duty_point(
    store: Store,
    actor: str | None,
    code: str,
    station_code: str,
    asset_code: str,
    duty_role: str,
    rated_flow_m3h: float,
    rated_head_m: float,
    rated_power_kw: float,
    *,
    min_speed_pct: float = 50.0,
    max_speed_pct: float = 100.0,
) -> Row:
    """Assign one pump asset to a station as duty, assist or standby."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    role = specs.require_choice(duty_role, DUTY_ROLES, "role")
    min_speed = specs.require_positive_at_most(min_speed_pct, "min_speed_pct", 100.0)
    max_speed = specs.require_positive_at_most(max_speed_pct, "max_speed_pct", 110.0)
    if max_speed < min_speed:
        raise invalid("max_speed_pct", "must not be below min_speed_pct")
    values: Row = {
        "role": role,
        "status": "active",
        "rated_flow_m3h": specs.require_positive(rated_flow_m3h, "rated_flow_m3h"),
        "rated_head_m": specs.require_positive(rated_head_m, "rated_head_m"),
        "rated_power_kw": specs.require_positive(rated_power_kw, "rated_power_kw"),
        "min_speed_pct": min_speed,
        "max_speed_pct": max_speed,
    }
    with store.transaction():
        station = get_station(store, station_code)
        if station["status"] == "retired":
            raise conflict("a retired station cannot take duty points")
        asset = assets.get_asset(store, asset_code)
        if asset["kind"] != "pump":
            raise invalid("asset", f"{asset['code']} is a {asset['kind']}, not a pump")
        if asset["plant_code"] != station["plant_code"]:
            raise invalid("asset", "pump asset belongs to another plant")
        clash = store.query_one(
            "SELECT code FROM pump_duty_points WHERE station_code = ? AND asset_code = ?",
            (station["code"], asset["code"]),
        )
        if clash is not None:
            raise duplicate("pump duty point", f"{station['code']}/{asset['code']}")
        if store.exists("pump_duty_points", code):
            raise duplicate("pump duty point", code)
        store.insert_row(
            "pump_duty_points",
            {
                "code": code,
                "station_code": station["code"],
                "asset_code": asset["code"],
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "pump_duty_point", code, str(station["code"]))
    return get_duty_point(store, code)


_DUTY_SELECT = (
    "SELECT d.*, a.name AS asset_name, a.status AS asset_status, s.plant_code"
    " FROM pump_duty_points d JOIN assets a ON a.code = d.asset_code"
    " JOIN pump_stations s ON s.code = d.station_code"
)


def get_duty_point(store: Store, code: str) -> Row:
    row = store.query_one(_DUTY_SELECT + " WHERE d.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("pump duty point", specs.require_code(code))
    points = store.query_one_required(
        "SELECT COUNT(*) AS n FROM pump_curve_points WHERE duty_code = ?", (row["code"],)
    )
    return {**row, "curve_points": int(points["n"])}


def list_duty_points(
    store: Store, station_code: str | None = None, role: str | None = None
) -> list[Row]:
    station = specs.optional_code(station_code, "station")
    checked = specs.optional_choice(role, DUTY_ROLES, "role")
    rows = store.query_all(
        "SELECT d.*, a.name AS asset_name, a.status AS asset_status,"
        " s.plant_code, COUNT(c.flow_m3h) AS curve_points"
        " FROM pump_duty_points d JOIN assets a ON a.code = d.asset_code"
        " JOIN pump_stations s ON s.code = d.station_code"
        " LEFT JOIN pump_curve_points c ON c.duty_code = d.code"
        " WHERE (? IS NULL OR d.station_code = ?) AND (? IS NULL OR d.role = ?)"
        " GROUP BY d.code ORDER BY d.station_code, d.role, d.code",
        (station, station, checked, checked),
    )
    return [{**row, "curve_points": int(row["curve_points"])} for row in rows]
