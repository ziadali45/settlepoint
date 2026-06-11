"""Pump-station tariff windows: priced hours for energy costing.

Windows are per station; overnight windows wrap past midnight.
Optimisation runs price energy through ``select_tariff``, which
picks the cheapest window covering the run hour unless a specific
window is named.
"""

from __future__ import annotations

from typing import Any

from settlepoint import pump_energy, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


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
        station = pump_energy.get_station(store, station_code)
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


def select_tariff(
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
