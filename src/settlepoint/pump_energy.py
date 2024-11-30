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

from settlepoint import entities, specs
from settlepoint.errors import invalid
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
