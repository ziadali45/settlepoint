"""Rotating-equipment vibration routes and severity zones.

Bearing wear announces itself in vibration velocity long before a
pump trips. Readings are judged against stated zone boundaries in
the spirit of ISO 20816 for medium machines — good below 2.3 mm/s,
satisfactory to 4.5, unsatisfactory to 7.1, unacceptable above —
and the trend per asset matters as much as the level: a doubling
since the previous route is flagged even inside the good zone.
"""

from __future__ import annotations

from typing import Any

from settlepoint import assets, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

ZONES = ((2.3, "good"), (4.5, "satisfactory"), (7.1, "unsatisfactory"))
BEARING_TEMP_ALARM_C = 90.0


def zone_for(velocity_mm_s: float) -> str:
    for boundary, name in ZONES:
        if velocity_mm_s <= boundary:
            return name
    return "unacceptable"


def record_reading(
    store: Store,
    actor: str | None,
    code: str,
    asset_code: str,
    measured_on: str,
    velocity_mm_s: float,
    *,
    bearing_temperature_c: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(measured_on, "measured_on").isoformat()
    velocity = specs.require_non_negative(velocity_mm_s, "velocity_mm_s")
    if bearing_temperature_c is not None and not 0 <= bearing_temperature_c <= 200:
        raise invalid("bearing_temperature_c", "must be between 0 and 200")
    with store.transaction():
        asset = assets.get_asset(store, asset_code)
        if store.exists("vibration_readings", code):
            raise duplicate("vibration reading", code)
        store.execute(
            "INSERT INTO vibration_readings (code, asset_code, measured_on,"
            " velocity_mm_s, bearing_temperature_c, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                asset["code"],
                day,
                velocity,
                bearing_temperature_c,
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "record",
            "vibration",
            str(asset["code"]),
            f"{velocity:g} mm/s {zone_for(velocity)}",
        )
    row = store.fetch_code("vibration_readings", "vibration reading", code)
    return {**row, "zone": zone_for(velocity)}


def list_readings(store: Store, asset_code: str | None = None) -> list[dict[str, Any]]:
    asset = specs.optional_code(asset_code, "asset")
    rows = store.list_rows("vibration_readings", "measured_on DESC, code", {"asset_code": asset})
    return [{**row, "zone": zone_for(float(row["velocity_mm_s"]))} for row in rows]


def vibration_summary(store: Store, plant_code: str | None = None) -> dict[str, Any]:
    """Latest zone and trend per asset, worst first."""
    plant = specs.optional_code(plant_code, "plant")
    asset_rows = store.query_all(
        "SELECT code, name, plant_code, kind, status FROM assets"
        " WHERE (? IS NULL OR plant_code = ?) AND status != 'retired'"
        " ORDER BY plant_code, code",
        (plant, plant),
    )
    entries = []
    for asset in asset_rows:
        readings = store.query_all(
            "SELECT measured_on, velocity_mm_s, bearing_temperature_c"
            " FROM vibration_readings WHERE asset_code = ?"
            " ORDER BY measured_on DESC, code DESC LIMIT 2",
            (asset["code"],),
        )
        if not readings:
            continue
        latest = readings[0]
        velocity = float(latest["velocity_mm_s"])
        previous = float(readings[1]["velocity_mm_s"]) if len(readings) > 1 else None
        change_pct = round(100.0 * (velocity - previous) / previous, 1) if previous else None
        temperature = latest["bearing_temperature_c"]
        entries.append(
            {
                **asset,
                "last_measured_on": latest["measured_on"],
                "velocity_mm_s": velocity,
                "zone": zone_for(velocity),
                "previous_velocity_mm_s": previous,
                "change_pct": change_pct,
                "doubled": bool(previous and velocity >= 2.0 * previous),
                "bearing_temperature_c": temperature,
                "bearing_hot": bool(
                    temperature is not None and float(temperature) >= BEARING_TEMP_ALARM_C
                ),
            }
        )
    entries.sort(key=lambda entry: -float(entry["velocity_mm_s"]))
    return {
        "plant_code": plant,
        "assets": entries,
        "unsatisfactory_or_worse": [
            e["code"] for e in entries if e["zone"] in ("unsatisfactory", "unacceptable")
        ],
        "doubled": [e["code"] for e in entries if e["doubled"]],
        "bearing_hot": [e["code"] for e in entries if e["bearing_hot"]],
        "partial": not entries,
    }
