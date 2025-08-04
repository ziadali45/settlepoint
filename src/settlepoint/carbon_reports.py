"""Carbon accounting reports: budgets versus measured reality.

Variance compares a plant's year-to-date measured emissions (the
``carbon_ledger`` scope split, factors stated) with the pro-rata
share of its annual budget and projects the year-end landing point
at the current run rate. The watchlist is the exception view:
plants projected over budget, registry factors gone stale, and
meters that have stopped reporting. Partial data is flagged, never
smoothed over.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

from settlepoint import carbon_factors, carbon_ledger, specs
from settlepoint.errors import invalid, not_found
from settlepoint.plants import get_plant
from settlepoint.store import Store

Row = dict[str, Any]


def _budget_for(store: Store, plant_code: str, year: int) -> Row | None:
    return store.query_one(
        "SELECT * FROM carbon_budgets WHERE plant_code = ? AND budget_year = ?", (plant_code, year)
    )


def _variance_row(store: Store, plant_code: str, year: int, as_of: date) -> Row:
    budget = _budget_for(store, plant_code, year)
    start = date(year, 1, 1)
    year_end = date(year, 12, 31)
    until = min(as_of, year_end)
    report = carbon_ledger.scope_report(store, plant_code, start.isoformat(), until.isoformat())
    days_in_year = 366 if calendar.isleap(year) else 365
    elapsed = (until - start).days + 1
    actual = float(report["total_kg"])
    row: Row = {
        "plant_code": plant_code,
        "budget_year": year,
        "as_of": until.isoformat(),
        "actual_kg": actual,
        "elapsed_days": elapsed,
        "days_in_year": days_in_year,
        "projected_year_kg": round(actual * days_in_year / elapsed, 3),
        "partial": report["partial"],
        "default_factor_kinds": report["default_factor_kinds"],
        "missing_chemical_factors": report["missing_chemical_factors"],
    }
    if budget is None:
        return {**row, "budget_code": None, "budget_kg": None, "on_track": None, "partial": True}
    ceiling = float(budget["budget_kg"])
    pro_rata = ceiling * elapsed / days_in_year
    return {
        **row,
        "budget_code": budget["code"],
        "budget_status": budget["status"],
        "budget_kg": ceiling,
        "pro_rata_kg": round(pro_rata, 3),
        "variance_vs_pro_rata_kg": round(actual - pro_rata, 3),
        "variance_vs_pro_rata_pct": round(100.0 * (actual - pro_rata) / pro_rata, 2),
        "budget_used_pct": round(100.0 * actual / ceiling, 2),
        "remaining_kg": round(ceiling - actual, 3),
        "on_track": row["projected_year_kg"] <= ceiling,
    }


def budget_variance(
    store: Store, plant_code: str, budget_year: int, *, as_of: str | None = None
) -> Row:
    """Year-to-date actuals against one plant's annual budget."""
    plant = get_plant(store, plant_code)
    year = specs.require_whole(budget_year, "budget_year", 2000, 2100)
    day = specs.as_of_day(as_of)
    if day < date(year, 1, 1):
        raise invalid("as_of", "precedes the budget year")
    if _budget_for(store, str(plant["code"]), year) is None:
        raise not_found("carbon budget", f"{plant['code']}/{year}")
    return _variance_row(store, str(plant["code"]), year, day)


def compare_budgets(store: Store, budget_year: int, *, as_of: str | None = None) -> Row:
    """Every plant ranked by projected share of its annual budget."""
    year = specs.require_whole(budget_year, "budget_year", 2000, 2100)
    day = specs.as_of_day(as_of)
    if day < date(year, 1, 1):
        raise invalid("as_of", "precedes the budget year")
    plants = store.query_all("SELECT code FROM plants ORDER BY code")
    rows = [_variance_row(store, str(p["code"]), year, day) for p in plants]
    for row in rows:
        row["projected_budget_pct"] = (
            round(100.0 * float(row["projected_year_kg"]) / float(row["budget_kg"]), 2)
            if row["budget_kg"]
            else None
        )
    ranked = sorted(
        rows,
        key=lambda r: (
            r["projected_budget_pct"] is None,
            r["projected_budget_pct"] or 0.0,
            r["plant_code"],
        ),
    )
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position if row["projected_budget_pct"] is not None else None
    return {
        "budget_year": year,
        "as_of": min(day, date(year, 12, 31)).isoformat(),
        "plants": ranked,
        "partial": any(row["partial"] for row in ranked) or not ranked,
    }
