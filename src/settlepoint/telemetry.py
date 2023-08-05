"""Sensor telemetry: threshold evaluation over recorded readings.

Online sensors (dissolved oxygen, ammonia, level, flow) report far
more often than laboratory samples. Readings are stored with a
quality flag; evaluation ignores bad-quality points, counts time
beyond low/high thresholds, finds the longest excursion, and flags
stale sensors that have stopped reporting. A sensor that breaches
its threshold repeatedly is an alarm candidate, and the summary
names them so operators can raise one deliberately.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor


def create_sensor(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    parameter: str,
    unit: str,
    *,
    low_threshold: float | None = None,
    high_threshold: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    parameter = specs.require_text(parameter, "parameter")
    unit = specs.require_text(unit, "unit")
    if low_threshold is not None and high_threshold is not None and low_threshold >= high_threshold:
        raise invalid("low_threshold", "must be below high_threshold")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("sensors", code):
            raise duplicate("sensor", code)
        store.execute(
            "INSERT INTO sensors (code, plant_code, name, parameter, unit,"
            " low_threshold, high_threshold, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                name,
                parameter,
                unit,
                low_threshold,
                high_threshold,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sensor", code, parameter)
    return get_sensor(store, code)


def get_sensor(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("sensors", "sensor", code)


def list_sensors(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, specs.SENSOR_STATUSES
    )
    return store.list_rows("sensors", "plant_code, code", filters)


def record_reading(
    store: Store,
    actor: str | None,
    sensor_code: str,
    recorded_at: str,
    value: float,
    quality: str = "good",
) -> dict[str, Any]:
    actor = require_actor(actor)
    moment = specs.parse_datetime(recorded_at, "recorded_at")
    quality = specs.require_choice(quality, specs.READING_QUALITIES, "quality")
    if value != value or value in (float("inf"), float("-inf")):
        raise invalid("value", "must be finite")
    with store.transaction():
        sensor = get_sensor(store, sensor_code)
        if sensor["status"] == "retired":
            raise invalid("status", "cannot record readings for a retired sensor")
        existing = store.query_one(
            "SELECT value FROM sensor_readings WHERE sensor_code = ? AND recorded_at = ?",
            (sensor["code"], specs.format_datetime(moment)),
        )
        if existing:
            raise duplicate("sensor reading", f"{sensor['code']}@{recorded_at}")
        store.execute(
            "INSERT INTO sensor_readings (sensor_code, recorded_at, value, quality)"
            " VALUES (?, ?, ?, ?)",
            (sensor["code"], specs.format_datetime(moment), value, quality),
        )
        store.audit(actor, "record", "sensor", str(sensor["code"]), f"value={value}")
    return {
        "sensor_code": sensor["code"],
        "recorded_at": specs.format_datetime(moment),
        "value": value,
        "quality": quality,
        "breach": _breach(sensor, value),
    }


def _breach(sensor: dict[str, Any], value: float) -> str | None:
    if sensor["low_threshold"] is not None and value < float(sensor["low_threshold"]):
        return "low"
    if sensor["high_threshold"] is not None and value > float(sensor["high_threshold"]):
        return "high"
    return None


def sensor_evaluation(
    store: Store, sensor_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Threshold excursions over good/suspect readings in a window."""
    sensor = get_sensor(store, sensor_code)
    rows = store.query_all(
        "SELECT recorded_at, value, quality FROM sensor_readings"
        " WHERE sensor_code = ? AND quality != 'bad'"
        " AND (? IS NULL OR recorded_at >= ?) AND (? IS NULL OR recorded_at <= ?)"
        " ORDER BY recorded_at",
        (sensor["code"], *specs.optional_datetime_range(since, until)),
    )
    values = [float(row["value"]) for row in rows]
    breaches = [
        {**row, "breach": _breach(sensor, float(row["value"]))}
        for row in rows
        if _breach(sensor, float(row["value"]))
    ]
    longest_run = 0
    run = 0
    for row in rows:
        run = run + 1 if _breach(sensor, float(row["value"])) else 0
        longest_run = max(longest_run, run)
    return {
        "sensor_code": sensor["code"],
        "plant_code": sensor["plant_code"],
        "parameter": sensor["parameter"],
        "unit": sensor["unit"],
        "readings": len(rows),
        "mean": round(sum(values) / len(values), 6) if values else None,
        "minimum": min(values) if values else None,
        "maximum": max(values) if values else None,
        "breaches": len(breaches),
        "breach_pct": round(100.0 * len(breaches) / len(rows), 2) if rows else None,
        "longest_breach_run": longest_run,
        "first_breach_at": breaches[0]["recorded_at"] if breaches else None,
        "last_reading_at": rows[-1]["recorded_at"] if rows else None,
        "partial": not rows,
    }


def telemetry_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None, stale_hours: float = 24.0
) -> dict[str, Any]:
    """Breaching and stale sensors across a plant (or everywhere)."""
    plant = specs.optional_code(plant_code, "plant")
    moment = specs.parse_datetime(as_of, "as_of") if as_of else specs.now_utc()
    sensors = list_sensors(store, plant, status="active")
    evaluations = []
    stale = []
    breaching = []
    for sensor in sensors:
        evaluation = sensor_evaluation(store, str(sensor["code"]))
        evaluations.append(evaluation)
        last = evaluation["last_reading_at"]
        if last is None:
            stale.append(sensor["code"])
        else:
            age_hours = (
                moment - specs.parse_datetime(str(last), "recorded_at")
            ).total_seconds() / 3600.0
            if age_hours > stale_hours:
                stale.append(sensor["code"])
        if evaluation["breaches"]:
            breaching.append(sensor["code"])
    return {
        "plant_code": plant,
        "as_of": specs.format_datetime(moment),
        "stale_hours": stale_hours,
        "sensors": len(sensors),
        "evaluations": evaluations,
        "breaching_sensors": breaching,
        "stale_sensors": stale,
    }
