"""Pump energy reporting: summary, monthly trend, plant ranking."""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]

_TOTALS_SQL = (
    "COUNT(r.code) AS runs,"
    " COALESCE(SUM(r.predicted_energy_kwh), 0) AS energy_kwh,"
    " COALESCE(SUM(r.volume_m3), 0) AS volume_m3,"
    " COALESCE(SUM(r.savings_kwh), 0) AS savings_kwh,"
    " COALESCE(SUM(r.savings_cents), 0) AS savings_cents,"
    " COALESCE(SUM(r.energy_cost_cents), 0) AS energy_cost_cents,"
    " COALESCE(SUM(r.verdict = 'optimal'), 0) AS optimal_runs"
)
_JOIN_SQL = " FROM pump_optimisation_runs r JOIN pump_stations s ON s.code = r.station_code"


def _dress(row: Row) -> Row:
    volume = float(row["volume_m3"])
    energy = float(row["energy_kwh"])
    return {
        **row,
        "runs": int(row["runs"]),
        "energy_kwh": round(energy, 3),
        "volume_m3": round(volume, 3),
        "savings_kwh": round(float(row["savings_kwh"]), 3),
        "savings_cents": int(row["savings_cents"]),
        "savings": specs.format_money(int(row["savings_cents"])),
        "energy_cost_cents": int(row["energy_cost_cents"]),
        "energy_cost": specs.format_money(int(row["energy_cost_cents"])),
        "optimal_runs": int(row["optimal_runs"]),
        "specific_energy_kwh_per_m3": round(energy / volume, 6) if volume else None,
    }


def pump_energy_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Optimisation energy, savings and specific energy for a plant."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    totals = store.query_one_required(
        f"SELECT {_TOTALS_SQL}" + _JOIN_SQL + " WHERE s.plant_code = ?"
        " AND r.run_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    stations = store.query_all(
        f"SELECT s.code AS station_code, s.name, s.status, {_TOTALS_SQL}"
        + _JOIN_SQL
        + " WHERE s.plant_code = ? AND r.run_on BETWEEN ? AND ?"
        " GROUP BY s.code ORDER BY s.code",
        (plant["code"], start, end),
    )
    registered = store.query_one_required(
        "SELECT COUNT(*) AS stations,"
        " COALESCE(SUM(status = 'active'), 0) AS active_stations"
        " FROM pump_stations WHERE plant_code = ?",
        (plant["code"],),
    )
    result = _dress(totals)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        **result,
        "stations": int(registered["stations"]),
        "active_stations": int(registered["active_stations"]),
        "by_station": [_dress(row) for row in stations],
        "partial": result["runs"] == 0,
    }


def pump_energy_trend(store: Store, plant_code: str) -> Row:
    """Monthly optimisation energy and savings for one plant."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        f"SELECT substr(r.run_on, 1, 7) AS month, {_TOTALS_SQL}"
        + _JOIN_SQL
        + " WHERE s.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [_dress(row) for row in rows]
    return {
        "plant_code": plant["code"],
        "months": months,
        "total_savings_cents": sum(int(month["savings_cents"]) for month in months),
        "partial": not months,
    }


def compare_pump_energy(store: Store, since: str, until: str) -> Row:
    """Rank plants by specific energy; unmeasured plants last."""
    start, end = specs.require_date_range(since, until)
    rows = store.query_all(
        f"SELECT p.code AS plant_code, p.name, {_TOTALS_SQL}"
        " FROM plants p LEFT JOIN pump_stations s ON s.plant_code = p.code"
        " LEFT JOIN pump_optimisation_runs r ON r.station_code = s.code"
        " AND r.run_on BETWEEN ? AND ? GROUP BY p.code ORDER BY p.code",
        (start, end),
    )
    dressed = [_dress(row) for row in rows]
    ranked = ranking.rank_summaries(dressed, "specific_energy_kwh_per_m3", higher_is_better=False)
    return {
        "since": start,
        "until": end,
        "plants": ranked,
        "best_plant": ranked[0]["plant_code"]
        if ranked and ranked[0]["specific_energy_kwh_per_m3"] is not None
        else None,
        "partial": any(row["runs"] == 0 for row in dressed),
    }
