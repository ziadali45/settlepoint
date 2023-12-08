"""Biogas CHP engine performance against methane energy.

Digester gas only pays when the combined heat and power engine
converts it: electrical efficiency against the methane energy in
the gas (9.97 kWh per m3 of methane, stated), heat recovery on
top, availability from run hours, and the gas that bypassed the
engine to flare. A day whose claimed electricity exceeds the
methane energy is refused outright, because that is a metering
error, not a breakthrough.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

METHANE_KWH_PER_M3 = 9.97
ELECTRICAL_FLOOR_PCT = 30.0
FLARE_CEILING_PCT = 10.0


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    methane_m3 = float(row["gas_m3"]) * float(row["methane_pct"]) / 100.0
    fuel_kwh = methane_m3 * METHANE_KWH_PER_M3
    electricity = float(row["electricity_kwh"])
    heat = float(row["heat_kwh"])
    gas_total = float(row["gas_m3"]) + float(row["flare_m3"])
    problems = []
    electrical_pct = 100.0 * electricity / fuel_kwh if fuel_kwh else None
    if electrical_pct is not None and electrical_pct < ELECTRICAL_FLOOR_PCT:
        problems.append("electrical_efficiency_low")
    flare_pct = 100.0 * float(row["flare_m3"]) / gas_total if gas_total else None
    if flare_pct is not None and flare_pct > FLARE_CEILING_PCT:
        problems.append("flare_share_high")
    return {
        "methane_m3": round(methane_m3, 1),
        "fuel_kwh": round(fuel_kwh, 1),
        "electrical_efficiency_pct": round(electrical_pct, 1)
        if electrical_pct is not None
        else None,
        "thermal_efficiency_pct": round(100.0 * heat / fuel_kwh, 1) if fuel_kwh else None,
        "total_efficiency_pct": round(100.0 * (electricity + heat) / fuel_kwh, 1)
        if fuel_kwh
        else None,
        "availability_pct": round(100.0 * float(row["run_hours"]) / 24.0, 1),
        "flare_share_pct": round(flare_pct, 1) if flare_pct is not None else None,
        "problems": problems,
        "performing": not problems,
    }


def record_run(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    gas_m3: float,
    methane_pct: float,
    electricity_kwh: float,
    run_hours: float,
    *,
    heat_kwh: float = 0.0,
    flare_m3: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    gas = specs.require_non_negative(gas_m3, "gas_m3")
    methane = specs.require_non_negative(methane_pct, "methane_pct")
    if methane > 100.0:
        raise invalid("methane_pct", "must be between 0 and 100")
    electricity = specs.require_non_negative(electricity_kwh, "electricity_kwh")
    heat = specs.require_non_negative(heat_kwh, "heat_kwh")
    fuel_kwh = gas * methane / 100.0 * METHANE_KWH_PER_M3
    if electricity + heat > fuel_kwh:
        raise invalid("electricity_kwh", "claimed output exceeds the methane energy in the gas")
    hours = specs.require_positive(run_hours, "run_hours")
    if hours > 24.0:
        raise invalid("run_hours", "a day has at most 24 run hours")
    flare = specs.require_non_negative(flare_m3, "flare_m3")
    values: dict[str, Any] = {
        "gas_m3": gas,
        "methane_pct": methane,
        "electricity_kwh": electricity,
        "heat_kwh": heat,
        "run_hours": hours,
        "flare_m3": flare,
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily("chp_runs", "CHP run", str(plant["code"]), "read_on", day, values)
        store.audit(actor, "record", "chp", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_runs(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT * FROM chp_runs WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC, plant_code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(row)} for row in rows]


def chp_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Energy-weighted efficiency, availability and flare share."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]), since, until)
    fuel = sum(float(day["fuel_kwh"]) for day in days)
    electricity = sum(float(day["electricity_kwh"]) for day in days)
    heat = sum(float(day["heat_kwh"]) for day in days)
    gas = sum(float(day["gas_m3"]) for day in days)
    flare = sum(float(day["flare_m3"]) for day in days)
    return {
        "plant_code": plant["code"],
        "days": len(days),
        "gas_m3": round(gas, 1),
        "flare_m3": round(flare, 1),
        "flare_share_pct": round(100.0 * flare / (gas + flare), 1) if gas + flare else None,
        "electricity_kwh": round(electricity, 1),
        "heat_kwh": round(heat, 1),
        "electrical_efficiency_pct": round(100.0 * electricity / fuel, 1) if fuel else None,
        "total_efficiency_pct": round(100.0 * (electricity + heat) / fuel, 1) if fuel else None,
        "availability_pct": round(
            100.0 * sum(float(day["run_hours"]) for day in days) / (24.0 * len(days)), 1
        )
        if days
        else None,
        "low_efficiency_days": [
            day["read_on"] for day in days if "electrical_efficiency_low" in day["problems"]
        ],
        "high_flare_days": [
            day["read_on"] for day in days if "flare_share_high" in day["problems"]
        ],
        "methane_kwh_per_m3": METHANE_KWH_PER_M3,
        "partial": not days,
    }


def chp_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly electrical efficiency and flare share."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]))
    months: dict[str, list[dict[str, Any]]] = {}
    for day in days:
        months.setdefault(str(day["read_on"])[:7], []).append(day)
    entries = []
    for month, rows in sorted(months.items()):
        fuel = sum(float(row["fuel_kwh"]) for row in rows)
        entries.append(
            {
                "month": month,
                "days": len(rows),
                "electricity_kwh": round(sum(float(row["electricity_kwh"]) for row in rows), 1),
                "electrical_efficiency_pct": round(
                    100.0 * sum(float(row["electricity_kwh"]) for row in rows) / fuel, 1
                )
                if fuel
                else None,
            }
        )
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by electrical efficiency over a shared period."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        chp_summary(store, str(plant["code"]), start, end) for plant in plants.list_plants(store)
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (
            summary["electrical_efficiency_pct"] is None,
            -(summary["electrical_efficiency_pct"] or 0.0),
        ),
    )
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "best_efficiency": ranked[0]["plant_code"]
        if ranked and ranked[0]["electrical_efficiency_pct"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }
