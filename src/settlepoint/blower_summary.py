"""Aeration period summaries, monthly trend and plant ranking.

Totals are load-weighted by construction: period transfer
efficiency is total oxygen demand over total oxygen supplied and
specific energy is total kilowatt-hours over total kilograms, so
a quiet day cannot flatter the month the way a mean of daily
ratios would. Plants rank on specific energy per kilogram of
oxygen transferred, lowest first, with unmeasured plants last.
"""

from __future__ import annotations

from typing import Any

from settlepoint import blower_opt, ranking
from settlepoint.store import Store

Row = dict[str, Any]


def _totals(rows: list[Row]) -> Row:
    energy = ranking.total(rows, "energy_kwh", 3)
    demand = ranking.total(rows, "oxygen_demand_kg", 3)
    supplied = ranking.total(rows, "oxygen_supplied_kg", 3)
    bod = ranking.total(rows, "bod_removed_kg", 3)
    nitrogen = ranking.total(rows, "nitrogen_removed_kg", 3)
    return {
        "observations": len(rows),
        "energy_kwh": energy,
        "air_nm3": ranking.total(rows, "air_nm3", 3),
        "oxygen_demand_kg": demand,
        "oxygen_supplied_kg": supplied,
        "ote_pct": round(100.0 * demand / supplied, 2) if supplied > 0 else None,
        "kwh_per_kg_o2": round(energy / demand, 4) if demand > 0 else None,
        "kwh_per_kg_bod": round(energy / bod, 4) if bod > 0 else None,
        "kwh_per_kg_nitrogen": round(energy / nitrogen, 4) if nitrogen > 0 else None,
        "bod_removed_kg": bod,
        "nitrogen_removed_kg": nitrogen,
        "energy_cost_cents": sum(int(row["energy_cost_cents"]) for row in rows),
        "mean_do_mg_l": ranking.mean(ranking.field_values(rows, "do_mg_l"), 3),
        "mean_temperature_c": ranking.mean(ranking.field_values(rows, "temperature_c"), 2),
    }


def _problem_counts(rows: list[Row]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        for problem in row["problems"]:
            counts[problem] = counts.get(problem, 0) + 1
    return dict(sorted(counts.items()))


def aeration_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> Row:
    """Period totals, problem counts and per-blower breakdown."""
    plant, rows = blower_opt.plant_observations(store, plant_code, since, until)
    by_blower: dict[str, list[Row]] = {}
    for row in rows:
        by_blower.setdefault(str(row["blower_code"]), []).append(row)
    breakdown = [
        {"blower_code": code, **_totals(blower_rows)}
        for code, blower_rows in sorted(by_blower.items())
    ]
    rated = [entry for entry in breakdown if entry["kwh_per_kg_o2"] is not None]
    best = min(rated, key=lambda entry: float(entry["kwh_per_kg_o2"]), default=None)
    worst = max(rated, key=lambda entry: float(entry["kwh_per_kg_o2"]), default=None)
    totals = _totals(rows)
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        **totals,
        "over_aerated_days": sum(1 for row in rows if "over_aeration" in row["problems"]),
        "under_aerated_days": sum(1 for row in rows if "under_aeration" in row["problems"]),
        "problem_days": [row["observed_on"] for row in rows if row["problems"]],
        "problem_counts": _problem_counts(rows),
        "blowers": breakdown,
        "most_efficient_blower": best["blower_code"] if best else None,
        "least_efficient_blower": worst["blower_code"] if worst else None,
        "partial": not rows or totals["oxygen_demand_kg"] == 0,
    }


def aeration_trend(store: Store, plant_code: str) -> Row:
    """Monthly aeration totals and specific energy for one plant."""
    plant, rows = blower_opt.plant_observations(store, plant_code)
    entries = [
        {"month": month, **_totals(month_rows), "problem_counts": _problem_counts(month_rows)}
        for month, month_rows in ranking.monthly_groups(rows, "observed_on")
    ]
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_aeration_plants(store: Store, since: str, until: str) -> Row:
    """Rank plants by kilowatt-hours per kilogram of oxygen."""
    return ranking.compare_plants(
        store,
        since,
        until,
        aeration_summary,
        "kwh_per_kg_o2",
        "most_efficient_plant",
        higher_is_better=False,
    )
