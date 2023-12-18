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

from settlepoint import plants, ranking, specs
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
    return ranking.list_daily_verdicts(store, "chp_runs", _verdict, plant_code, since, until)


def chp_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Energy-weighted efficiency, availability and flare share."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]), since, until)
    fuel = ranking.total(days, "fuel_kwh", 6)
    electricity = ranking.total(days, "electricity_kwh", 6)
    heat = ranking.total(days, "heat_kwh", 6)
    gas = ranking.total(days, "gas_m3", 6)
    flare = ranking.total(days, "flare_m3", 6)
    return {
        "plant_code": plant["code"],
        "days": len(days),
        "gas_m3": round(gas, 1),
        "flare_m3": round(flare, 1),
        "flare_share_pct": ranking.pct(flare, gas + flare),
        "electricity_kwh": round(electricity, 1),
        "heat_kwh": round(heat, 1),
        "electrical_efficiency_pct": ranking.pct(electricity, fuel),
        "total_efficiency_pct": ranking.pct(electricity + heat, fuel),
        "availability_pct": ranking.pct(ranking.total(days, "run_hours", 6), 24.0 * len(days)),
        "low_efficiency_days": ranking.problem_days(days, "electrical_efficiency_low"),
        "high_flare_days": ranking.problem_days(days, "flare_share_high"),
        "methane_kwh_per_m3": METHANE_KWH_PER_M3,
        "partial": not days,
    }


def chp_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly electrical efficiency and flare share."""
    plant = plants.get_plant(store, plant_code)
    days = list_runs(store, str(plant["code"]))
    entries = [
        {
            "month": month,
            "days": len(rows),
            "electricity_kwh": ranking.total(rows, "electricity_kwh", 1),
            "electrical_efficiency_pct": ranking.pct(
                ranking.total(rows, "electricity_kwh", 6), ranking.total(rows, "fuel_kwh", 6)
            ),
        }
        for month, rows in ranking.monthly_groups(days)
    ]
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by electrical efficiency over a shared period."""
    return ranking.compare_plants(
        store, since, until, chp_summary, "electrical_efficiency_pct", "best_efficiency"
    )
