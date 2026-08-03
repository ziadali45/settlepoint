"""Grit capture reporting: unit summary, trend, comparison, capacity.

Read-only views over the units, readings and removals recorded
in ``grit``. Capture is flow-weighted and volatile share
mass-weighted, so storm days are not averaged away, and primary
capacity counts only the units that see the full flow.
"""

from __future__ import annotations

from typing import Any

from settlepoint import grit, plants, ranking, specs
from settlepoint.store import Store


def unit_summary(
    store: Store, unit_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Capture, washing quality and removals; capture is flow-weighted
    and volatile share mass-weighted, so storm days are not averaged away."""
    unit = grit.get_unit(store, unit_code)
    days = grit.list_readings(store, str(unit["code"]), since, until)
    start, _, end, _ = specs.optional_date_range(since, until)
    removals = [
        removal
        for removal in grit.list_removals(store, str(unit["code"]))
        if (start is None or str(removal["removed_on"]) >= start)
        and (end is None or str(removal["removed_on"]) <= end)
    ]
    flow = ranking.total(days, "flow_m3d", 1)
    captured = ranking.total(days, "grit_captured_kg", 2)
    capture = round(captured * 1000.0 / flow, 3) if flow else None
    organic = ranking.total(days, "organic_kg", 2)
    return {
        "unit_code": unit["code"],
        "plant_code": unit["plant_code"],
        "kind": unit["kind"],
        "status": unit["status"],
        "days": len(days),
        "flow_m3": flow,
        "grit_captured_kg": captured,
        "capture_kg_per_ml": capture,
        "benchmark_capture_kg_per_ml": grit.BENCHMARK_CAPTURE_KG_PER_ML,
        "capture_vs_benchmark_pct": (
            ranking.pct(capture, grit.BENCHMARK_CAPTURE_KG_PER_ML) if capture is not None else None
        ),
        "mean_volatile_pct": ranking.mean(ranking.field_values(days, "volatile_pct"), 2),
        "captured_weighted_volatile_pct": ranking.pct(organic, captured, 2),
        "poorly_washed_days": ranking.problem_days(days, "poorly_washed"),
        "capture_below_benchmark_days": ranking.problem_days(days, "capture_below_benchmark"),
        "flow_above_design_days": ranking.problem_days(days, "flow_above_design"),
        "washwater_m3": ranking.total(days, "washwater_m3", 2),
        "mean_run_hours": ranking.mean(ranking.field_values(days, "run_hours"), 2),
        "removals": len(removals),
        "removed_wet_tonnes": ranking.total(removals, "wet_tonnes", 3),
        "removal_cost": specs.format_money(sum(int(item["cost_cents"]) for item in removals)),
        "partial": not days,
    }


def grit_trend(store: Store, unit_code: str) -> dict[str, Any]:
    """Monthly capture rate and volatile share for one unit."""
    unit = grit.get_unit(store, unit_code)
    months: list[dict[str, Any]] = []
    for month, days in ranking.monthly_groups(grit.list_readings(store, str(unit["code"]))):
        flow = ranking.total(days, "flow_m3d", 1)
        captured = ranking.total(days, "grit_captured_kg", 2)
        months.append(
            {
                "month": month,
                "days": len(days),
                "flow_m3": flow,
                "grit_captured_kg": captured,
                "capture_kg_per_ml": round(captured * 1000.0 / flow, 3) if flow else None,
                "mean_volatile_pct": ranking.mean(ranking.field_values(days, "volatile_pct"), 2),
                "poorly_washed_days": len(ranking.problem_days(days, "poorly_washed")),
            }
        )
    measured = [item for item in months if item["capture_kg_per_ml"] is not None]
    best = max(measured, key=lambda item: item["capture_kg_per_ml"] or 0.0, default=None)
    return {
        "unit_code": unit["code"],
        "months": months,
        "best_capture_month": best["month"] if best else None,
        "partial": not months,
    }


def compare_units(store: Store, plant_code: str) -> dict[str, Any]:
    """Rank a plant's grit units by flow-weighted capture rate."""
    plant = plants.get_plant(store, plant_code)
    summaries = [
        unit_summary(store, str(unit["code"]))
        for unit in grit.list_units(store, str(plant["code"]))
    ]
    ranked = ranking.rank_summaries(summaries, "capture_kg_per_ml")
    measured = bool(ranked) and ranked[0]["capture_kg_per_ml"] is not None
    return {
        "plant_code": plant["code"],
        "units": ranked,
        "best_capture": ranked[0]["unit_code"] if measured else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Primary grit capacity against peak flow. Classifiers and washers
    treat the grit stream, so they are excluded, not double-counted."""
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    in_service = [
        unit
        for unit in grit.list_units(store, str(plant["code"]))
        if unit["status"] == "in_service"
    ]
    counted = [unit for unit in in_service if unit["kind"] in grit.PRIMARY_KINDS]
    capacity = sum(float(unit["design_flow_m3d"]) for unit in counted)
    return {
        "plant_code": plant["code"],
        "counted_units": [unit["code"] for unit in counted],
        "excluded_units": [
            unit["code"] for unit in in_service if unit["kind"] not in grit.PRIMARY_KINDS
        ],
        "design_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "utilisation_pct": ranking.pct(peak, capacity),
        "covers_peak": capacity >= peak,
        "partial": not counted,
    }
