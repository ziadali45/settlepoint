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

import math
from decimal import ROUND_HALF_UP, Decimal
from itertools import pairwise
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


def hydraulic_power_kw(flow_m3h: float, head_m: float, efficiency_pct: float) -> float:
    """Shaft power for a flow/head at a stated wire-to-water efficiency."""
    return 9.81 * (flow_m3h / 3600.0) * head_m / (efficiency_pct / 100.0)


def add_curve_point(
    store: Store,
    actor: str | None,
    duty_code: str,
    flow_m3h: float,
    head_m: float,
    efficiency_pct: float,
    *,
    measured_power_kw: float | None = None,
) -> Row:
    """Add or replace one efficiency-curve point on a duty point."""
    actor = require_actor(actor)
    flow = specs.require_positive(flow_m3h, "flow_m3h")
    head = specs.require_positive(head_m, "head_m")
    efficiency = specs.require_positive_at_most(efficiency_pct, "efficiency_pct", 100.0)
    measured = None
    if measured_power_kw is not None:
        measured = specs.require_positive(measured_power_kw, "measured_power_kw")
    with store.transaction():
        duty = get_duty_point(store, duty_code)
        if duty["status"] == "retired":
            raise conflict("a retired duty point cannot take curve points")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO pump_curve_points (duty_code, flow_m3h, head_m,"
            " efficiency_pct, measured_power_kw, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (duty_code, flow_m3h) DO UPDATE SET"
            " head_m = excluded.head_m, efficiency_pct = excluded.efficiency_pct,"
            " measured_power_kw = excluded.measured_power_kw",
            (duty["code"], flow, head, efficiency, measured, now),
        )
        store.audit(actor, "curve_point", "pump_duty_point", str(duty["code"]), f"{flow:g}")
    return next(p for p in list_curve_points(store, str(duty["code"])) if p["flow_m3h"] == flow)


def list_curve_points(store: Store, duty_code: str) -> list[Row]:
    duty = get_duty_point(store, duty_code)
    rows = store.query_all(
        "SELECT * FROM pump_curve_points WHERE duty_code = ? ORDER BY flow_m3h", (duty["code"],)
    )
    points = []
    for row in rows:
        predicted = hydraulic_power_kw(
            float(row["flow_m3h"]), float(row["head_m"]), float(row["efficiency_pct"])
        )
        measured = row["measured_power_kw"]
        points.append(
            {
                **row,
                "predicted_power_kw": round(predicted, 3),
                "measured_deviation_pct": (
                    round(100.0 * (float(measured) - predicted) / predicted, 2)
                    if measured is not None
                    else None
                ),
                "specific_energy_kwh_per_m3": round(predicted / float(row["flow_m3h"]), 6),
            }
        )
    return points


def efficiency_at(points: list[Row], flow_m3h: float) -> float:
    """Linearly interpolated efficiency, clamped at the curve ends."""
    ordered = sorted(points, key=lambda p: float(p["flow_m3h"]))
    if flow_m3h <= float(ordered[0]["flow_m3h"]):
        return float(ordered[0]["efficiency_pct"])
    if flow_m3h >= float(ordered[-1]["flow_m3h"]):
        return float(ordered[-1]["efficiency_pct"])
    for lower, upper in pairwise(ordered):
        low_flow, high_flow = float(lower["flow_m3h"]), float(upper["flow_m3h"])
        if low_flow <= flow_m3h <= high_flow:
            span = high_flow - low_flow
            share = (flow_m3h - low_flow) / span if span else 0.0
            return float(lower["efficiency_pct"]) + share * (
                float(upper["efficiency_pct"]) - float(lower["efficiency_pct"])
            )
    return float(ordered[-1]["efficiency_pct"])  # pragma: no cover - clamped above


def create_tariff_window(
    store: Store,
    actor: str | None,
    code: str,
    station_code: str,
    tariff_name: str,
    start_hour: int,
    end_hour: int,
    price_per_kwh: str,
) -> Row:
    """Register one priced tariff window; overnight windows wrap."""
    start = specs.require_int_between(start_hour, "start_hour", 0, 23)
    end = specs.require_int_between(end_hour, "end_hour", 1, 24)
    if end == start:
        raise invalid("end_hour", "a tariff window cannot span the whole day")
    price = specs.parse_tariff_millicents(price_per_kwh, "price_per_kwh")
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        station = get_station(store, station_code)
        if station["status"] == "retired":
            raise conflict("a retired station cannot take tariff windows")
        if store.exists("pump_tariff_windows", code):
            raise duplicate("pump tariff window", code)
        store.insert_row(
            "pump_tariff_windows",
            {
                "code": code,
                "station_code": station["code"],
                "name": specs.require_text(tariff_name, "name"),
                "start_hour": start,
                "end_hour": end,
                "price_millicents_per_kwh": price,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "create", "pump_tariff", code, str(station["code"]))
    return get_tariff_window(store, code)


def _tariff_payload(row: Row) -> Row:
    millicents = int(row["price_millicents_per_kwh"])
    price = f"{millicents / 100000:.5f}".rstrip("0").rstrip(".") or "0"
    return {
        **row,
        "price_per_kwh": price,
        "overnight": int(row["end_hour"]) < int(row["start_hour"]),
    }


def list_tariff_windows(store: Store, station_code: str | None = None) -> list[Row]:
    station = specs.optional_code(station_code, "station")
    rows = store.query_all(
        "SELECT * FROM pump_tariff_windows WHERE (? IS NULL OR station_code = ?)"
        " ORDER BY station_code, start_hour, code",
        (station, station),
    )
    return [_tariff_payload(row) for row in rows]


def get_tariff_window(store: Store, code: str) -> Row:
    return _tariff_payload(store.fetch_code("pump_tariff_windows", "pump tariff window", code))


def tariff_covers(window: Row, hour: int) -> bool:
    start, end = int(window["start_hour"]), int(window["end_hour"])
    return start <= hour < end if end > start else hour >= start or hour < end


def _select_tariff(
    store: Store, station_code: str, tariff_code: str | None, hour: int | None
) -> Row:
    windows = list_tariff_windows(store, station_code)
    if tariff_code:
        window = get_tariff_window(store, tariff_code)
        if window["station_code"] != station_code:
            raise invalid("tariff", "tariff window belongs to another station")
        if hour is not None and not tariff_covers(window, hour):
            raise conflict(f"tariff {window['code']} does not cover hour {hour}")
        return window
    if not windows:
        raise conflict("station has no tariff windows; energy cannot be priced")
    covering = [w for w in windows if hour is None or tariff_covers(w, hour)]
    if not covering:
        raise conflict(f"no tariff window covers hour {hour}")
    return min(covering, key=lambda w: (int(w["price_millicents_per_kwh"]), str(w["code"])))


def _candidates(store: Store, station_code: str) -> list[Row]:
    duties = store.query_all(
        "SELECT d.* FROM pump_duty_points d JOIN assets a ON a.code = d.asset_code"
        " WHERE d.station_code = ? AND d.status = 'active'"
        " AND a.status IN ('operational', 'degraded') ORDER BY d.code",
        (station_code,),
    )
    points = store.query_all(
        "SELECT c.* FROM pump_curve_points c"
        " JOIN pump_duty_points d ON d.code = c.duty_code"
        " WHERE d.station_code = ? ORDER BY c.duty_code, c.flow_m3h",
        (station_code,),
    )
    curves: dict[str, list[Row]] = {}
    for point in points:
        curves.setdefault(str(point["duty_code"]), []).append(point)
    return [{**duty, "curve": curves.get(str(duty["code"]), [])} for duty in duties]


def _evaluate(combo: tuple[Row, ...], target_flow: float, target_head: float) -> Row | None:
    """Feasible speed/power for one selection, or None when infeasible."""
    if any(not duty["curve"] for duty in combo):
        return None
    rated_total = sum(float(duty["rated_flow_m3h"]) for duty in combo)
    speed = max(
        max(float(duty["min_speed_pct"]) for duty in combo),
        100.0 * target_flow / rated_total,
        max(100.0 * math.sqrt(target_head / float(duty["rated_head_m"])) for duty in combo),
    )
    if speed > min(float(duty["max_speed_pct"]) for duty in combo) + 1e-9:
        return None
    selections = []
    for duty in combo:
        share = target_flow * float(duty["rated_flow_m3h"]) / rated_total
        efficiency = efficiency_at(duty["curve"], share / (speed / 100.0))
        power = hydraulic_power_kw(share, target_head, efficiency)
        if power > float(duty["rated_power_kw"]) + 1e-9:
            return None
        selections.append(
            {
                "duty_code": duty["code"],
                "asset_code": duty["asset_code"],
                "role": duty["role"],
                "speed_pct": round(speed, 2),
                "flow_m3h": round(share, 3),
                "power_kw": round(power, 3),
                "efficiency_pct": round(efficiency, 2),
            }
        )
    return {
        "codes": tuple(str(duty["code"]) for duty in combo),
        "speed_pct": speed,
        "power_kw": sum(float(item["power_kw"]) for item in selections),
        "selections": selections,
    }


def _energy_cents(energy_kwh: float, millicents_per_kwh: int) -> int:
    exact = Decimal(str(energy_kwh)) * millicents_per_kwh / Decimal(1000)
    return int(exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
