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


def accounting_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Scope totals plus ledger, budget and abatement state for a period."""
    report = carbon_ledger.scope_report(store, plant_code, since, until)
    plant = str(report["plant_code"])
    ledger = store.query_one_required(
        "SELECT COUNT(*) AS frozen_months, COALESCE(SUM(total_kg), 0) AS frozen_kg,"
        " COALESCE(SUM(partial), 0) AS partial_months FROM carbon_ledger_months"
        " WHERE plant_code = ? AND status = 'frozen' AND month_start BETWEEN ? AND ?",
        (plant, report["since"][:7] + "-01", report["until"][:7] + "-01"),
    )
    projects = store.query_one_required(
        "SELECT COUNT(*) AS projects,"
        " COALESCE(SUM(CASE WHEN status = 'complete' THEN 1 ELSE 0 END), 0) AS complete,"
        " COALESCE(SUM(capex_cents), 0) AS capex_cents,"
        " COALESCE(SUM(expected_kg_per_year), 0) AS expected_kg_per_year"
        " FROM abatement_projects WHERE plant_code = ? AND status <> 'cancelled'",
        (plant,),
    )
    savings = store.query_one_required(
        "SELECT COALESCE(SUM(s.realised_kg), 0) AS realised_kg,"
        " COALESCE(SUM(s.saving_cents), 0) AS realised_saving_cents"
        " FROM abatement_savings s JOIN abatement_projects p ON p.code = s.project_code"
        " WHERE p.plant_code = ? AND s.period_month BETWEEN ? AND ?",
        (plant, report["since"][:7] + "-01", report["until"][:7] + "-01"),
    )
    budgets = store.query_all(
        "SELECT code, budget_year, budget_kg, status FROM carbon_budgets"
        " WHERE plant_code = ? ORDER BY budget_year",
        (plant,),
    )
    return {
        **report,
        "frozen_months": int(ledger["frozen_months"]),
        "frozen_kg": round(float(ledger["frozen_kg"]), 3),
        "partial_frozen_months": int(ledger["partial_months"]),
        "projects": int(projects["projects"]),
        "complete_projects": int(projects["complete"]),
        "project_capex_cents": int(projects["capex_cents"]),
        "expected_kg_per_year": round(float(projects["expected_kg_per_year"]), 3),
        "realised_kg": round(float(savings["realised_kg"]), 3),
        "realised_saving_cents": int(savings["realised_saving_cents"]),
        "budgets": budgets,
    }


def ledger_trend(store: Store, plant_code: str) -> Row:
    """Frozen monthly totals and intensity, change versus prior month."""
    plant = get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT month_start, total_kg, flow_m3, partial FROM carbon_ledger_months"
        " WHERE plant_code = ? AND status = 'frozen' ORDER BY month_start",
        (plant["code"],),
    )
    months: list[Row] = []
    previous: float | None = None
    for row in rows:
        flow = float(row["flow_m3"])
        intensity = float(row["total_kg"]) / flow if flow else None
        change = (
            round(100.0 * (intensity - previous) / previous, 2)
            if intensity is not None and previous
            else None
        )
        months.append(
            {
                "month": str(row["month_start"])[:7],
                "total_kg": round(float(row["total_kg"]), 3),
                "flow_m3": round(flow, 3),
                "kg_co2e_per_m3": round(intensity, 6) if intensity is not None else None,
                "intensity_change_pct": change,
                "partial": bool(row["partial"]),
            }
        )
        if intensity is not None:
            previous = intensity
    measured = [m for m in months if m["kg_co2e_per_m3"] is not None]
    return {
        "plant_code": plant["code"],
        "months": months,
        "best_month": min(measured, key=lambda m: m["kg_co2e_per_m3"])["month"]
        if measured
        else None,
        "worst_month": max(measured, key=lambda m: m["kg_co2e_per_m3"])["month"]
        if measured
        else None,
        "partial": not measured or any(m["partial"] for m in months),
    }


def factor_coverage(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Which meters reported, and which figures rest on which basis."""
    report = carbon_ledger.scope_report(store, plant_code, since, until)
    meters = store.query_all(
        "SELECT m.code, m.kind, COUNT(r.reading_date) AS readings,"
        " MAX(r.reading_date) AS last_reading_on FROM energy_meters m"
        " LEFT JOIN energy_readings r ON r.meter_code = m.code"
        "   AND r.reading_date BETWEEN ? AND ?"
        " WHERE m.plant_code = ? GROUP BY m.code ORDER BY m.code",
        (report["since"], report["until"], report["plant_code"]),
    )
    silent = [str(m["code"]) for m in meters if int(m["readings"]) == 0]
    registry_lines = sum(1 for line in report["lines"] if line["basis"] == "registry")
    return {
        "plant_code": report["plant_code"],
        "since": report["since"],
        "until": report["until"],
        "meters": meters,
        "silent_meters": silent,
        "lines": len(report["lines"]),
        "registry_lines": registry_lines,
        "default_factor_kinds": report["default_factor_kinds"],
        "missing_chemical_factors": report["missing_chemical_factors"],
        "partial": report["partial"] or bool(silent),
    }


def watchlist(store: Store, *, as_of: str | None = None) -> Row:
    """Plants over trajectory, stale factors and silent meters."""
    day = specs.as_of_day(as_of)
    budgets = store.query_all(
        "SELECT plant_code FROM carbon_budgets WHERE budget_year = ? AND status = 'active'"
        " ORDER BY plant_code",
        (day.year,),
    )
    over = []
    for budget in budgets:
        row = _variance_row(store, str(budget["plant_code"]), day.year, day)
        if row["on_track"] is False:
            over.append(
                {
                    "plant_code": row["plant_code"],
                    "budget_kg": row["budget_kg"],
                    "projected_year_kg": row["projected_year_kg"],
                    "variance_vs_pro_rata_pct": row["variance_vs_pro_rata_pct"],
                }
            )
    stale_before = (day - timedelta(days=carbon_factors.STALE_AFTER_DAYS)).isoformat()
    stale = store.query_all(
        "SELECT code, source_kind, chemical_code, effective_from FROM emission_factors"
        " WHERE status = 'active' AND effective_from < ?"
        " AND (effective_until IS NULL OR effective_until >= ?) ORDER BY effective_from, code",
        (stale_before, day.isoformat()),
    )
    window_start = (day - timedelta(days=30)).isoformat()
    silent = store.query_all(
        "SELECT m.plant_code, m.code AS meter_code, m.kind,"
        " MAX(r.reading_date) AS last_reading_on FROM energy_meters m"
        " LEFT JOIN energy_readings r ON r.meter_code = m.code AND r.reading_date <= ?"
        " GROUP BY m.code HAVING last_reading_on IS NULL OR last_reading_on < ?"
        " ORDER BY m.plant_code, m.code",
        (day.isoformat(), window_start),
    )
    return {
        "as_of": day.isoformat(),
        "over_trajectory": over,
        "stale_factors": stale,
        "silent_meters": silent,
        "problems": len(over) + len(stale) + len(silent),
        "partial": bool(over or stale or silent),
    }
