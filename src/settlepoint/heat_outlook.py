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

from settlepoint import heat_recovery, plants, ranking, specs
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

    return ranking.monthly_trend("plant_code", plant["code"], days, metrics)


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
