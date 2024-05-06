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

from settlepoint import dose_opt, specs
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
