"""Dosing advice and league tables built on fitted trial curves.

The recommendation inverts the saturating curve from ``dose_opt``
for a stated influent and target effluent, then prices that dose
from the chemical catalogue. An unreachable target, thin trial
data, a forecast temperature far from the trialled range, or an
unpriced chemical each make the answer partial instead of
pretending precision the trials do not support.
"""

from __future__ import annotations

from typing import Any

from settlepoint import dose_opt, plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

Row = dict[str, Any]
TEMPERATURE_TOLERANCE_C = 5.0


def _predicted_effluent(influent: float, r_max: float, k_value: float, dose: float) -> float:
    return influent * (1.0 - r_max * dose / (k_value + dose))


def recommend_dose(
    store: Store,
    plant_code: str,
    chemical_code: str,
    parameter: str,
    influent_mg_l: float,
    target_mg_l: float,
    flow_m3d: float,
    *,
    current_dose_mg_l: float | None = None,
    temperature_c: float | None = None,
) -> Row:
    """Dose predicted to hit a target effluent, with cost and flags."""
    influent = specs.require_positive(influent_mg_l, "influent_mg_l")
    target = specs.require_non_negative(target_mg_l, "target_mg_l")
    flow = specs.require_positive(flow_m3d, "flow_m3d")
    current = (
        specs.require_non_negative(current_dose_mg_l, "current_dose_mg_l")
        if current_dose_mg_l is not None
        else None
    )
    forecast_temp = (
        specs.require_non_negative(temperature_c, "temperature_c")
        if temperature_c is not None
        else None
    )
    if forecast_temp is not None and forecast_temp > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    plant, chemical, rows = dose_opt.series_rows(store, plant_code, chemical_code, parameter)
    points = dose_opt.removal_points(rows)
    fit = dose_opt.fit_curve(points)
    distinct = len({dose for dose, _ in points})
    confidence = dose_opt.confidence_grade(len(points), distinct, fit["r_squared"] if fit else None)
    payload: Row = {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "parameter": parameter.strip().lower(),
        "influent_mg_l": influent,
        "target_mg_l": target,
        "flow_m3d": flow,
        "trials_used": len(points),
        "confidence": confidence,
        "recommended_dose_mg_l": None,
        "reachable": False,
        "flags": [],
        "partial": True,
    }
    if fit is None:
        payload["flags"] = ["insufficient_trials"]
        return payload
    r_max, k_value = float(fit["_r_max"]), float(fit["_k"])
    required_removal = 1.0 - target / influent
    payload["max_removal_pct"] = fit["max_removal_pct"]
    payload["best_achievable_mg_l"] = round(influent * (1.0 - r_max), 4)
    if required_removal <= 0:
        dose = 0.0
        payload["flags"].append("target_already_met_without_dose")
    elif required_removal >= r_max:
        payload["flags"].append("target_beyond_fitted_maximum")
        return payload
    else:
        dose = k_value * required_removal / (r_max - required_removal)
    payload["reachable"] = True
    payload["recommended_dose_mg_l"] = round(dose, 3)
    payload["predicted_effluent_mg_l"] = round(
        _predicted_effluent(influent, r_max, k_value, dose), 4
    )
    payload["sensitivity"] = [
        {
            "dose_factor": factor,
            "dose_mg_l": round(dose * factor, 3),
            "predicted_effluent_mg_l": round(
                _predicted_effluent(influent, r_max, k_value, dose * factor), 4
            ),
        }
        for factor in (0.8, 1.0, 1.2)
    ]
    chemical_kg = flow * dose / 1000.0
    removed_kg = flow * (influent - target) / 1000.0
    payload["chemical_kg_per_day"] = round(chemical_kg, 3)
    payload["removed_kg_per_day"] = round(removed_kg, 3)
    unit_cost = int(chemical["unit_cost_cents"])
    if chemical["unit"] == "kg" and unit_cost > 0:
        cost_cents = round(chemical_kg * unit_cost)
        payload["chemical_cost_cents_per_day"] = cost_cents
        payload["cost_per_kg_removed_cents"] = (
            round(cost_cents / removed_kg, 2) if removed_kg > 0 else None
        )
    else:
        payload["chemical_cost_cents_per_day"] = None
        payload["cost_per_kg_removed_cents"] = None
        payload["flags"].append("chemical_cost_unknown")
    if current is not None:
        payload["current_dose_mg_l"] = current
        payload["current_predicted_effluent_mg_l"] = round(
            _predicted_effluent(influent, r_max, k_value, current), 4
        )
        if dose > 0 and current > dose * dose_opt.OVER_DOSE_RATIO:
            payload["flags"].append("over_dosing")
        elif dose > 0 and current < dose * dose_opt.UNDER_DOSE_RATIO:
            payload["flags"].append("under_dosing")
        elif dose == 0 and current > 0:
            payload["flags"].append("over_dosing")
        else:
            payload["flags"].append("dose_near_recommendation")
        if payload["chemical_cost_cents_per_day"] is not None:
            current_cost = round(flow * current / 1000.0 * unit_cost)
            payload["daily_saving_cents"] = current_cost - int(
                payload["chemical_cost_cents_per_day"]
            )
    if forecast_temp is not None and rows:
        mean_temp = sum(float(row["temperature_c"]) for row in rows) / len(rows)
        payload["trial_mean_temperature_c"] = round(mean_temp, 1)
        if abs(forecast_temp - mean_temp) > TEMPERATURE_TOLERANCE_C:
            payload["flags"].append("temperature_outside_trialled_range")
            if confidence == "high":
                payload["confidence"] = "medium"
    payload["partial"] = (
        payload["confidence"] == "low" or "chemical_cost_unknown" in payload["flags"]
    )
    return payload


def _load_weighted_removal(rows: list[Row]) -> float | None:
    influent = sum(float(r["flow_m3d"]) * float(r["influent_mg_l"]) for r in rows)
    effluent = sum(float(r["flow_m3d"]) * float(r["effluent_mg_l"]) for r in rows)
    return ranking.pct(influent - effluent, influent)


def _dressed_totals(rows: list[Row], chemical: Row) -> tuple[list[Row], float, list[int]]:
    """Verdict-dressed trials with removed mass and known costs."""
    dressed = [{**row, **dose_opt.trial_verdict(row, chemical)} for row in rows]
    removed = ranking.total(dressed, "removed_kg", 3)
    costs = [
        int(row["chemical_cost_cents"]) for row in dressed if row["chemical_cost_cents"] is not None
    ]
    return dressed, removed, costs


def _unit_cost(costs: list[int], removed_kg: float) -> float | None:
    return round(sum(costs) / removed_kg, 2) if costs and removed_kg > 0 else None


def dose_summary(
    store: Store,
    plant_code: str,
    chemical_code: str,
    parameter_name: str,
    since: str | None = None,
    until: str | None = None,
) -> Row:
    """Trial totals, load-weighted removal and unit cost for a series."""
    plant, chemical, rows = dose_opt.series_rows(
        store, plant_code, chemical_code, parameter_name, since=since, until=until
    )
    dressed, removed, costs = _dressed_totals(rows, chemical)
    priced = [row for row in dressed if row["cost_per_kg_removed_cents"] is not None]
    best = min(priced, key=lambda row: float(row["cost_per_kg_removed_cents"]), default=None)
    fit = dose_opt.fit_response(store, plant_code, chemical_code, parameter_name, since, until)
    return {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "parameter": parameter_name.strip().lower(),
        "trials": len(rows),
        "first_trial_on": rows[0]["trialled_on"] if rows else None,
        "last_trial_on": rows[-1]["trialled_on"] if rows else None,
        "mean_dose_mg_l": ranking.mean(ranking.field_values(rows, "dose_mg_l"), 3),
        "mean_temperature_c": ranking.mean(ranking.field_values(rows, "temperature_c"), 1),
        "load_weighted_removal_pct": _load_weighted_removal(rows),
        "removed_kg": removed,
        "chemical_kg": ranking.total(dressed, "chemical_kg", 3),
        "chemical_cost_cents": sum(costs) if costs else None,
        "cost_per_kg_removed_cents": _unit_cost(costs, removed),
        "best_trial_code": best["code"] if best else None,
        "problem_trials": [row["code"] for row in dressed if row["problems"]],
        "confidence": fit["confidence"],
        "partial": not rows or bool(fit["partial"]),
    }


def dose_trend(store: Store, plant_code: str, chemical_code: str, parameter: str) -> Row:
    """Monthly dose, removal and unit-cost trend for one series."""
    plant, chemical, rows = dose_opt.series_rows(store, plant_code, chemical_code, parameter)

    def metrics(month_rows: list[Row]) -> Row:
        dressed, removed, costs = _dressed_totals(month_rows, chemical)
        return {
            "trials": len(month_rows),
            "mean_dose_mg_l": ranking.mean(ranking.field_values(month_rows, "dose_mg_l"), 3),
            "load_weighted_removal_pct": _load_weighted_removal(month_rows),
            "chemical_kg": ranking.total(dressed, "chemical_kg", 3),
            "cost_per_kg_removed_cents": _unit_cost(costs, removed),
        }

    entries = [
        {"month": month, **metrics(month_rows)}
        for month, month_rows in ranking.monthly_groups(rows, "trialled_on")
    ]
    return {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "parameter": parameter.strip().lower(),
        "months": entries,
        "partial": not entries,
    }


def compare_dose_plants(
    store: Store, chemical_code: str, parameter: str, since: str, until: str
) -> Row:
    """Rank plants by chemical cost per kilogram removed in a period."""
    start, end = specs.require_date_range(since, until)
    summaries = [
        dose_summary(store, str(plant["code"]), chemical_code, parameter, start, end)
        for plant in plants.list_plants(store)
    ]
    ranked = ranking.rank_summaries(summaries, "cost_per_kg_removed_cents", higher_is_better=False)
    measured = bool(ranked) and ranked[0]["cost_per_kg_removed_cents"] is not None
    return {
        "chemical_code": chemical_code.strip().upper(),
        "parameter": parameter.strip().lower(),
        "since": start,
        "until": end,
        "plants": ranked,
        "cheapest_cost_per_kg": ranked[0]["plant_code"] if measured else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }
