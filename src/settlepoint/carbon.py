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

from dataclasses import dataclass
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


@dataclass(frozen=True)
class CarbonQuery:
    """One intensity question: a plant, a window, a grid factor."""

    plant_code: str
    since: str
    until: str
    electricity_factor: float | None = None

    def period(self) -> tuple[date, date, int]:
        start = specs.parse_date(self.since, "since")
        end = specs.parse_date(self.until, "until")
        if end < start:
            raise invalid("until", "must not precede since")
        return start, end, (end - start).days + 1

    def factors(self) -> dict[str, float]:
        factors = dict(DEFAULT_FACTORS_KG_PER_UNIT)
        if self.electricity_factor is not None:
            factors["electricity"] = specs.require_non_negative(
                self.electricity_factor, "electricity_factor"
            )
        return factors


def _period(since: str, until: str) -> tuple[date, date, int]:
    return CarbonQuery("", since, until).period()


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


def carbon_report(store: Store, query: CarbonQuery) -> dict[str, Any]:
    """Emissions and intensity per m3 treated and per kg BOD removed."""
    plant = get_plant(store, query.plant_code)
    start, end, days = query.period()
    factors = query.factors()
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


def monthly_trend(store: Store, query: CarbonQuery) -> dict[str, Any]:
    """Month-by-month emissions and intensity, with change versus prior."""
    plant = get_plant(store, query.plant_code)
    start, end, _days = query.period()
    if (end.year - start.year) * 12 + end.month - start.month > 60:
        raise invalid("until", "trend window must not exceed 61 months")
    factors = query.factors()
    energy_rows = store.query_all(
        "SELECT substr(r.reading_date, 1, 7) AS month, m.kind,"
        " SUM(r.consumption) AS consumption"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE m.plant_code = ? AND r.reading_date BETWEEN ? AND ?"
        " GROUP BY month, m.kind ORDER BY month, m.kind",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    flow_rows = store.query_all(
        "SELECT substr(reading_date, 1, 7) AS month, SUM(flow_m3) AS flow_m3,"
        " COUNT(*) AS days FROM flow_readings"
        " WHERE plant_code = ? AND reading_date BETWEEN ? AND ?"
        " GROUP BY month ORDER BY month",
        (plant["code"], start.isoformat(), end.isoformat()),
    )
    flow_by_month = {str(row["month"]): row for row in flow_rows}
    months: dict[str, dict[str, Any]] = {}
    for row in energy_rows:
        month = str(row["month"])
        entry = months.setdefault(
            month, {"month": month, "emissions_kg": 0.0, "electricity_kwh": 0.0}
        )
        consumption = float(row["consumption"])
        entry["emissions_kg"] += consumption * factors[str(row["kind"])]
        if row["kind"] == "electricity":
            entry["electricity_kwh"] += consumption
    for month, flow in flow_by_month.items():
        entry = months.setdefault(
            month, {"month": month, "emissions_kg": 0.0, "electricity_kwh": 0.0}
        )
        entry["flow_m3"] = float(flow["flow_m3"])
        entry["flow_days"] = int(flow["days"])
    series = []
    previous_intensity: float | None = None
    for month in sorted(months):
        entry = months[month]
        flow_m3 = float(entry.get("flow_m3", 0.0))
        intensity = entry["emissions_kg"] / flow_m3 if flow_m3 else None
        change = None
        if intensity is not None and previous_intensity:
            change = round(100.0 * (intensity - previous_intensity) / previous_intensity, 2)
        series.append(
            {
                "month": month,
                "emissions_kg": round(float(entry["emissions_kg"]), 3),
                "electricity_kwh": round(float(entry["electricity_kwh"]), 3),
                "flow_m3": round(flow_m3, 3),
                "flow_days": int(entry.get("flow_days", 0)),
                "kg_co2e_per_m3": round(intensity, 6) if intensity is not None else None,
                "intensity_change_pct": change,
            }
        )
        if intensity is not None:
            previous_intensity = intensity
    intensities = [s["kg_co2e_per_m3"] for s in series if s["kg_co2e_per_m3"] is not None]
    return {
        "plant_code": plant["code"],
        "since": start.isoformat(),
        "until": end.isoformat(),
        "months": series,
        "best_month": min(series, key=lambda s: s["kg_co2e_per_m3"] or float("inf"))["month"]
        if intensities
        else None,
        "worst_month": max(series, key=lambda s: s["kg_co2e_per_m3"] or float("-inf"))["month"]
        if intensities
        else None,
        "partial": not intensities,
    }


def compare_plants(
    store: Store, since: str, until: str, *, electricity_factor: float | None = None
) -> dict[str, Any]:
    """Intensity league table across every plant with energy or flow data."""
    start, end, _days = _period(since, until)
    plants = store.query_all("SELECT code FROM plants ORDER BY code")
    rows = []
    for plant in plants:
        report = carbon_report(
            store,
            CarbonQuery(str(plant["code"]), start.isoformat(), end.isoformat(), electricity_factor),
        )
        rows.append(
            {
                "plant_code": report["plant_code"],
                "total_emissions_kg": report["total_emissions_kg"],
                "total_flow_m3": report["total_flow_m3"],
                "kg_co2e_per_m3": report["kg_co2e_per_m3"],
                "kwh_per_m3": report["kwh_per_m3"],
                "kg_co2e_per_kg_bod_removed": report["kg_co2e_per_kg_bod_removed"],
                "partial": report["partial"],
            }
        )
    ranked = sorted(
        rows,
        key=lambda r: (r["kg_co2e_per_m3"] is None, r["kg_co2e_per_m3"] or 0.0, r["plant_code"]),
    )
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position if row["kg_co2e_per_m3"] is not None else None
    return {
        "since": start.isoformat(),
        "until": end.isoformat(),
        "plants": ranked,
        "partial": any(row["partial"] for row in ranked) or not ranked,
    }
