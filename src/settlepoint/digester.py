"""Anaerobic digester gas yield and stability.

A healthy digester converts volatile solids to methane steadily;
a souring one shows falling methane share and a rising volatile
acids to alkalinity ratio before gas production collapses. Daily
readings are judged on specific gas yield per kg VS fed, methane
content, temperature band and the VA/alkalinity ratio, with the
energy value of the methane stated from its calorific value.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

METHANE_KWH_PER_M3 = 9.94
VA_ALKALINITY_ALARM = 0.4
METHANE_MIN_PCT = 55.0
TEMP_MIN_C = 35.0
TEMP_MAX_C = 40.0


def _assess(row: dict[str, Any]) -> dict[str, Any]:
    feed = float(row["feed_vs_kg"])
    gas = float(row["gas_m3"])
    methane_m3 = gas * float(row["methane_pct"]) / 100.0
    ratio = None
    if row["volatile_acids_mg_l"] is not None and row["alkalinity_mg_l"]:
        ratio = float(row["volatile_acids_mg_l"]) / float(row["alkalinity_mg_l"])
    problems = []
    if float(row["methane_pct"]) < METHANE_MIN_PCT:
        problems.append("low_methane")
    if ratio is not None and ratio > VA_ALKALINITY_ALARM:
        problems.append("souring_risk")
    if not TEMP_MIN_C <= float(row["temperature_c"]) <= TEMP_MAX_C:
        problems.append("temperature_out_of_band")
    return {
        **row,
        "specific_gas_yield_m3_per_kg_vs": round(gas / feed, 3) if feed else None,
        "methane_m3": round(methane_m3, 1),
        "energy_kwh": round(methane_m3 * METHANE_KWH_PER_M3, 1),
        "va_alkalinity_ratio": round(ratio, 3) if ratio is not None else None,
        "problems": problems,
        "stable": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    feed_vs_kg: float,
    gas_m3: float,
    methane_pct: float,
    temperature_c: float,
    *,
    volatile_acids_mg_l: float | None = None,
    alkalinity_mg_l: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    feed = specs.require_non_negative(feed_vs_kg, "feed_vs_kg")
    gas = specs.require_non_negative(gas_m3, "gas_m3")
    if not 0 <= methane_pct <= 100:
        raise invalid("methane_pct", "must be between 0 and 100")
    if not 0 <= temperature_c <= 80:
        raise invalid("temperature_c", "must be between 0 and 80")
    if volatile_acids_mg_l is not None:
        specs.require_non_negative(volatile_acids_mg_l, "volatile_acids_mg_l")
    if alkalinity_mg_l is not None:
        specs.require_positive(alkalinity_mg_l, "alkalinity_mg_l")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "digester_readings",
            "digester reading",
            str(plant["code"]),
            "read_on",
            day,
            {
                "feed_vs_kg": feed,
                "gas_m3": gas,
                "methane_pct": methane_pct,
                "temperature_c": temperature_c,
                "volatile_acids_mg_l": volatile_acids_mg_l,
                "alkalinity_mg_l": alkalinity_mg_l,
            },
        )
        store.audit(actor, "record", "digester", str(plant["code"]), f"{day} gas {gas:g} m3")
    row = store.query_one_required(
        "SELECT * FROM digester_readings WHERE plant_code = ? AND read_on = ?", (plant["code"], day)
    )
    return _assess(row)


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT * FROM digester_readings WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
    return [_assess(row) for row in rows]


def digester_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Period gas yield, methane energy and unstable days."""
    plant = plants.get_plant(store, plant_code)
    readings = list(reversed(list_readings(store, str(plant["code"]), since, until)))
    feed = sum(float(row["feed_vs_kg"]) for row in readings)
    gas = sum(float(row["gas_m3"]) for row in readings)
    methane_m3 = sum(float(row["methane_m3"]) for row in readings)
    unstable = [row for row in readings if not row["stable"]]
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        "readings": len(readings),
        "feed_vs_kg": round(feed, 1),
        "gas_m3": round(gas, 1),
        "specific_gas_yield_m3_per_kg_vs": round(gas / feed, 3) if feed else None,
        "methane_m3": round(methane_m3, 1),
        "energy_kwh": round(methane_m3 * METHANE_KWH_PER_M3, 1),
        "mean_methane_pct": round(
            sum(float(row["methane_pct"]) for row in readings) / len(readings), 1
        )
        if readings
        else None,
        "unstable_days": unstable,
        "stable_days": len(readings) - len(unstable),
        "partial": not readings,
    }


def digester_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly specific gas yield with best and worst months named."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(read_on, 1, 7) AS month, COUNT(*) AS days,"
        " SUM(feed_vs_kg) AS feed_vs_kg, SUM(gas_m3) AS gas_m3,"
        " AVG(methane_pct) AS mean_methane_pct"
        " FROM digester_readings WHERE plant_code = ?"
        " GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "days": int(row["days"]),
            "feed_vs_kg": round(float(row["feed_vs_kg"]), 1),
            "gas_m3": round(float(row["gas_m3"]), 1),
            "specific_gas_yield_m3_per_kg_vs": round(
                float(row["gas_m3"]) / float(row["feed_vs_kg"]), 3
            )
            if float(row["feed_vs_kg"])
            else None,
            "mean_methane_pct": round(float(row["mean_methane_pct"]), 1),
        }
        for row in rows
    ]
    rated = [m for m in months if m["specific_gas_yield_m3_per_kg_vs"] is not None]
    return {
        "plant_code": plant["code"],
        "months": months,
        "best_month": max(rated, key=lambda m: float(m["specific_gas_yield_m3_per_kg_vs"]))["month"]
        if rated
        else None,
        "worst_month": min(rated, key=lambda m: float(m["specific_gas_yield_m3_per_kg_vs"]))[
            "month"
        ]
        if rated
        else None,
        "partial": not months,
    }
