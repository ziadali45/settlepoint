"""Heat-recovery outlook: summaries, trend, capacity and cold snaps.

Effectiveness is useful recovered heat over demand, energy
weighted over the period rather than averaged from daily
percentages. The cold-snap outlook fits the plant's own
demand-versus-ambient slope when at least three days are
recorded and says partial when it cannot, instead of borrowing
a generic degree-day factor.
"""

from __future__ import annotations

from typing import Any

from settlepoint import heat_recovery, plants, ranking, ranking_trends, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

_RECOVERED = "(jacket_kwh + exhaust_kwh + effluent_kwh)"
_DEMAND = "(sludge_demand_kwh + building_demand_kwh + other_demand_kwh)"


def heat_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    plant = plants.get_plant(store, plant_code)
    row = store.query_one_required(
        f"SELECT COUNT(*) AS days, COALESCE(SUM({_RECOVERED}), 0) AS recovered,"
        f" COALESCE(SUM({_DEMAND}), 0) AS demand,"
        f" COALESCE(SUM(MIN({_RECOVERED}, {_DEMAND})), 0) AS useful,"
        " COALESCE(SUM(boiler_heat_kwh), 0) AS boiler,"
        f" COALESCE(SUM(MAX({_DEMAND} - {_RECOVERED} - boiler_heat_kwh, 0)), 0) AS unmet,"
        " AVG(ambient_temp_c) AS mean_ambient, MIN(ambient_temp_c) AS coldest"
        " FROM heat_days WHERE plant_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)",
        (plant["code"], *specs.optional_date_range(since, until)),
    )
    days = int(row["days"])
    demand = float(row["demand"])
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        "days": days,
        "recovered_kwh": round(float(row["recovered"]), 1),
        "demand_kwh": round(demand, 1),
        "useful_kwh": round(float(row["useful"]), 1),
        "boiler_heat_kwh": round(float(row["boiler"]), 1),
        "boiler_share_pct": ranking.pct(float(row["boiler"]), demand),
        "unmet_kwh": round(float(row["unmet"]), 1),
        "effectiveness_pct": ranking.pct(float(row["useful"]), demand),
        "mean_ambient_temp_c": round(float(row["mean_ambient"]), 1) if days else None,
        "coldest_ambient_temp_c": row["coldest"] if days else None,
        "partial": days == 0,
    }


def heat_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly effectiveness, boiler share and unmet heat."""
    plant = plants.get_plant(store, plant_code)
    days = list(reversed(heat_recovery.list_days(store, str(plant["code"]))))

    def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
        demand = ranking.total(rows, "demand_kwh", 6)
        return {
            "recovered_kwh": ranking.total(rows, "recovered_kwh", 1),
            "demand_kwh": round(demand, 1),
            "effectiveness_pct": ranking.pct(ranking.total(rows, "useful_kwh", 6), demand),
            "boiler_share_pct": ranking.pct(ranking.total(rows, "boiler_heat_kwh", 6), demand),
            "unmet_kwh": ranking.total(rows, "unmet_kwh", 1),
        }

    return ranking_trends.monthly_trend("plant_code", plant["code"], days, metrics)


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by heat-recovery effectiveness over a shared period."""
    return ranking.compare_plants(
        store,
        since,
        until,
        lambda s, code, start, end: heat_summary(s, code, start, end),
        "effectiveness_pct",
        "best_effectiveness",
    )


def capacity(store: Store, plant_code: str) -> dict[str, Any]:
    """Installed recoverable kilowatts against active sink demand."""
    plant = plants.get_plant(store, plant_code)
    sources = store.query_all(
        "SELECT kind, COUNT(*) AS units,"
        " SUM(capacity_kw * recovery_efficiency_pct / 100.0) AS recoverable_kw"
        " FROM heat_sources WHERE plant_code = ? AND status = 'in_service'"
        " GROUP BY kind ORDER BY kind",
        (plant["code"],),
    )
    sinks = store.query_all(
        "SELECT kind, COUNT(*) AS units, SUM(demand_kw) AS demand_kw"
        " FROM heat_sinks WHERE plant_code = ? AND status = 'active'"
        " GROUP BY kind ORDER BY kind",
        (plant["code"],),
    )
    recoverable = sum(float(row["recoverable_kw"]) for row in sources)
    demand = sum(float(row["demand_kw"]) for row in sinks)
    return {
        "plant_code": plant["code"],
        "sources_by_kind": sources,
        "sinks_by_kind": sinks,
        "recoverable_kw": round(recoverable, 1),
        "sink_demand_kw": round(demand, 1),
        "headroom_kw": round(recoverable - demand, 1),
        "coverage_pct": ranking.pct(recoverable, demand),
        "covers_demand": bool(sources and sinks) and recoverable >= demand,
        "partial": not sources or not sinks,
    }


def cold_snap(store: Store, plant_code: str, forecast_temp_c: float) -> dict[str, Any]:
    """Expected heat demand and boiler need at a forecast temperature.

    Demand is projected from the least-squares slope of the
    plant's own recorded days; expected recovery is the mean of
    days within 2 C of the forecast, falling back to the overall
    mean and flagged partial when no similar day exists.
    """
    plant = plants.get_plant(store, plant_code)
    if not -30.0 <= forecast_temp_c <= 50.0:
        raise invalid("forecast_temp_c", "must be between -30 and 50")
    days = heat_recovery.list_days(store, str(plant["code"]))
    similar = [day for day in days if abs(float(day["ambient_temp_c"]) - forecast_temp_c) <= 2.0]
    slope = None
    predicted = None
    if len(days) >= 3:
        temps = ranking.field_values(days, "ambient_temp_c")
        demands = ranking.field_values(days, "demand_kwh")
        mean_temp = sum(temps) / len(temps)
        mean_demand = sum(demands) / len(demands)
        spread = sum((temp - mean_temp) ** 2 for temp in temps)
        if spread:
            slope = (
                sum(
                    (temp - mean_temp) * (demand - mean_demand)
                    for temp, demand in zip(temps, demands, strict=True)
                )
                / spread
            )
            predicted = max(mean_demand + slope * (forecast_temp_c - mean_temp), 0.0)
    basis = similar if similar else days
    expected_recovered = ranking.mean(ranking.field_values(basis, "recovered_kwh"), 1)
    boiler_needed = None
    if predicted is not None and expected_recovered is not None:
        boiler_needed = round(max(predicted - expected_recovered, 0.0), 1)
    return {
        "plant_code": plant["code"],
        "forecast_temp_c": forecast_temp_c,
        "recorded_days": len(days),
        "similar_days": len(similar),
        "demand_slope_kwh_per_c": round(slope, 2) if slope is not None else None,
        "predicted_demand_kwh": round(predicted, 1) if predicted is not None else None,
        "expected_recovered_kwh": expected_recovered,
        "boiler_needed_kwh": boiler_needed,
        "mean_similar_boiler_kwh": ranking.mean(
            ranking.field_values(similar, "boiler_heat_kwh"), 1
        ),
        "partial": predicted is None or not similar,
    }
