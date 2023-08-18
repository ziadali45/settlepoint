"""Energy and carbon intensity reporting.

Consumption alone does not compare plants: a large works will always
burn more kilowatt-hours than a small one. Intensity divides energy
and emissions by the work done — cubic metres treated and kilograms
of BOD removed — so trends and plant-to-plant comparisons mean
something. Emission factors are planning defaults in kg CO2e per
metered unit; callers may override the electricity factor because
grid intensity varies by region and year, and the report always
states the factors it used rather than hiding them.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import loads, specs
from settlepoint.errors import invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store

# kg CO2e per metered unit (kWh, m3, L, m3, kWh). Solar generation
# carries no scope-2 emissions; biogas is counted at its combustion
# factor only, with the avoided grid import reported separately.
DEFAULT_FACTORS_KG_PER_UNIT: dict[str, float] = {
    "electricity": 0.42,
    "natural_gas": 1.88,
    "diesel": 2.68,
    "biogas": 0.11,
    "solar": 0.0,
}


def _factors(electricity_factor: float | None) -> dict[str, float]:
    factors = dict(DEFAULT_FACTORS_KG_PER_UNIT)
    if electricity_factor is not None:
        factors["electricity"] = specs.require_non_negative(
            electricity_factor, "electricity_factor"
        )
    return factors


def _period(since: str, until: str) -> tuple[date, date, int]:
    start = specs.parse_date(since, "since")
    end = specs.parse_date(until, "until")
    if end < start:
        raise invalid("until", "must not precede since")
    return start, end, (end - start).days + 1


def _energy_by_kind(store: Store, plant_code: str, since: str, until: str) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT m.kind, m.unit, COUNT(r.reading_date) AS readings,"
        " COALESCE(SUM(r.consumption), 0) AS consumption,"
        " COALESCE(SUM(r.cost_cents), 0) AS cost_cents"
        " FROM energy_meters m LEFT JOIN energy_readings r"
        "   ON r.meter_code = m.code AND r.reading_date BETWEEN ? AND ?"
        " WHERE m.plant_code = ? GROUP BY m.kind, m.unit ORDER BY m.kind",
        (since, until, plant_code),
    )


def _flow_total(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    return store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS total_flow_m3,"
        " COALESCE(SUM(rainfall_mm), 0) AS rainfall_mm"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant_code, since, until),
    )


def carbon_report(
    store: Store,
    plant_code: str,
    since: str,
    until: str,
    *,
    electricity_factor: float | None = None,
) -> dict[str, Any]:
    """Emissions and intensity per m3 treated and per kg BOD removed."""
    plant = get_plant(store, plant_code)
    start, end, days = _period(since, until)
    factors = _factors(electricity_factor)
    by_kind = []
    total_kg = 0.0
    electricity_kwh = 0.0
    generated_kwh = 0.0
    total_cost = 0
    for row in _energy_by_kind(store, str(plant["code"]), start.isoformat(), end.isoformat()):
        kind = str(row["kind"])
        consumption = float(row["consumption"])
        emissions = consumption * factors[kind]
        total_kg += emissions
        total_cost += int(row["cost_cents"])
        if kind == "electricity":
            electricity_kwh += consumption
        if kind == "solar":
            generated_kwh += consumption
        by_kind.append(
            {
                "kind": kind,
                "unit": row["unit"],
                "readings": int(row["readings"]),
                "consumption": round(consumption, 3),
                "factor_kg_per_unit": factors[kind],
                "emissions_kg": round(emissions, 3),
                "cost_cents": int(row["cost_cents"]),
                "share_pct": None,
            }
        )
    for entry in by_kind:
        entry["share_pct"] = (
            round(100.0 * float(entry["emissions_kg"]) / total_kg, 1) if total_kg else None
        )
    flow = _flow_total(store, str(plant["code"]), start.isoformat(), end.isoformat())
    total_flow = float(flow["total_flow_m3"])
    bod = loads.load_report(store, str(plant["code"]), "bod5", start.isoformat(), end.isoformat())
    removed_per_day = bod["removed_kg_d"]
    removed_total = round(float(removed_per_day) * days, 3) if removed_per_day is not None else None
    avoided_kg = generated_kwh * factors["electricity"]
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "days": days,
        "factors_kg_per_unit": factors,
        "by_kind": by_kind,
        "total_emissions_kg": round(total_kg, 3),
        "total_emissions_tonnes": round(total_kg / 1000.0, 4),
        "electricity_kwh": round(electricity_kwh, 3),
        "generated_kwh": round(generated_kwh, 3),
        "avoided_emissions_kg": round(avoided_kg, 3),
        "energy_cost_cents": total_cost,
        "total_flow_m3": round(total_flow, 3),
        "recorded_flow_days": int(flow["days"]),
        "kg_co2e_per_m3": round(total_kg / total_flow, 6) if total_flow else None,
        "kwh_per_m3": round(electricity_kwh / total_flow, 6) if total_flow else None,
        "bod_removed_kg_d": removed_per_day,
        "bod_removed_kg_estimate": removed_total,
        "kg_co2e_per_kg_bod_removed": round(total_kg / removed_total, 4) if removed_total else None,
        "kwh_per_kg_bod_removed": round(electricity_kwh / removed_total, 4)
        if removed_total
        else None,
        "partial": total_flow == 0 or removed_total is None or not by_kind,
    }
