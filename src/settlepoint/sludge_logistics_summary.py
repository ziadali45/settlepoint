"""Weekly logistics summary, trend, plant compare and watchlist."""

from __future__ import annotations

from typing import Any

from settlepoint import plants, queries, ranking, sludge_logistics, specs
from settlepoint.store import Store

Row = dict[str, Any]
AGEING_DAYS = 14
WATCH_FILL_PCT = 85.0


def logistics_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """One plant's logistics over run weeks in a period, plus storage now."""
    plant = plants.get_plant(store, plant_code)
    start, end = specs.require_date_range(since, until)
    totals = store.query_one_required(
        "SELECT COUNT(DISTINCT r.code) AS runs,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.wet_tonnes END), 0)"
        "   AS assigned_wet,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.dry_tonnes END), 0)"
        "   AS assigned_dry,"
        " COALESCE(SUM(CASE WHEN a.status = 'unassigned' THEN a.wet_tonnes END), 0)"
        "   AS unassigned_wet,"
        " COALESCE(SUM(a.cost_cents), 0) AS cost_cents,"
        " COALESCE(SUM(a.co2_kg), 0) AS co2_kg,"
        " COUNT(DISTINCT a.load_code) AS loads,"
        " COALESCE(SUM(CASE WHEN a.actual_wet_tonnes IS NOT NULL"
        "   THEN a.actual_cost_cents - a.cost_cents END), 0) AS variance_cents"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE b.plant_code = ? AND r.week_start >= ? AND r.week_start <= ?"
        " AND r.status IN ('draft', 'frozen')",
        (plant["code"], start, end),
    )
    forecast = sludge_logistics.storage_forecast(store, str(plant["code"]))
    cost = int(totals["cost_cents"])
    dry = round(float(totals["assigned_dry"]), 3)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "runs": int(totals["runs"]),
        "loads": int(totals["loads"]),
        "assigned_wet_tonnes": round(float(totals["assigned_wet"]), 3),
        "assigned_dry_tonnes": dry,
        "unassigned_wet_tonnes": round(float(totals["unassigned_wet"]), 3),
        "total_cost_cents": cost,
        "co2_kg": round(float(totals["co2_kg"]), 2),
        "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        "delivery_variance_cents": int(totals["variance_cents"]),
        "storage_fill_pct": forecast["fill_pct"],
        "days_of_storage": forecast["days_of_storage"],
        "partial": int(totals["runs"]) == 0 or float(totals["unassigned_wet"]) > 0,
    }


def logistics_trend(store: Store, plant_code: str) -> Row:
    """Monthly assigned and unassigned tonnage and cost for one plant."""

    def dress(row: Row) -> Row:
        dry = round(float(row["assigned_dry"]), 3)
        cost = int(row["cost_cents"])
        return {
            "month": row["month"],
            "runs": int(row["runs"]),
            "assigned_wet_tonnes": round(float(row["assigned_wet"]), 3),
            "assigned_dry_tonnes": dry,
            "unassigned_wet_tonnes": round(float(row["unassigned_wet"]), 3),
            "total_cost_cents": cost,
            "co2_kg": round(float(row["co2_kg"]), 2),
            "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        }

    return queries.plant_monthly_trend(
        store,
        plant_code,
        "SELECT substr(r.week_start, 1, 7) AS month, COUNT(DISTINCT r.code) AS runs,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.wet_tonnes END), 0)"
        "   AS assigned_wet,"
        " COALESCE(SUM(CASE WHEN a.status = 'assigned' THEN a.dry_tonnes END), 0)"
        "   AS assigned_dry,"
        " COALESCE(SUM(CASE WHEN a.status = 'unassigned' THEN a.wet_tonnes END), 0)"
        "   AS unassigned_wet,"
        " COALESCE(SUM(a.cost_cents), 0) AS cost_cents,"
        " COALESCE(SUM(a.co2_kg), 0) AS co2_kg"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE b.plant_code = ? AND r.status IN ('draft', 'frozen')"
        " GROUP BY month ORDER BY month",
        dress,
        total=("total_cost_cents", "total_cost_cents"),
    )


def compare_logistics(store: Store, since: str, until: str) -> Row:
    """Rank plants by logistics cost per dry tonne over one period."""
    return ranking.compare_plants(
        store,
        since,
        until,
        logistics_summary,
        "cost_per_dry_tonne_cents",
        "cheapest_plant",
        higher_is_better=False,
    )
