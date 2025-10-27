"""Judging one WET test: quality, LC50/EC50, NOEC/LOEC, toxic units.

The model constants live in ``toxicity`` and are restated in
every payload, so a reader never has to guess which rule
produced a verdict. Invalid tests (failed quality criteria) and
partial tests (missing control or too few dilutions) are
reported as such; neither is ever dressed up as compliant.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import toxicity

Row = dict[str, Any]


def _quality_problems(test: Row, control: Row | None) -> list[str]:
    problems = []
    if test["status"] == "voided":
        problems.append("test_voided")
    if float(test["control_survival_pct"]) < float(test["control_min_survival_pct"]):
        problems.append("control_survival_below_minimum")
    if float(test["dissolved_oxygen_mg_l"]) < toxicity.DISSOLVED_OXYGEN_MIN_MG_L:
        problems.append("dissolved_oxygen_below_minimum")
    if not toxicity.TEMPERATURE_MIN_C <= float(test["temperature_c"]) <= toxicity.TEMPERATURE_MAX_C:
        problems.append("temperature_out_of_range")
    if not toxicity.PH_MIN <= float(test["ph"]) <= toxicity.PH_MAX:
        problems.append("ph_out_of_range")
    if control is not None:
        mean = float(control["mean_response"])
        if mean <= 0:
            problems.append("control_response_zero")
        elif 100.0 * float(control["sd_response"]) / mean > toxicity.CONTROL_CV_MAX_PCT:
            problems.append("control_cv_above_maximum")
    return problems


def _dilution_entries(control: Row, dilutions: list[Row]) -> list[Row]:
    control_mean = float(control["mean_response"])
    control_var = float(control["sd_response"]) ** 2 / int(control["replicates"])
    entries = []
    for row in dilutions:
        mean = float(row["mean_response"])
        inhibition = 100.0 * (control_mean - mean) / control_mean
        se = math.sqrt(control_var + float(row["sd_response"]) ** 2 / int(row["replicates"]))
        significant = (
            inhibition >= toxicity.SIGNIFICANCE_INHIBITION_PCT
            and (control_mean - mean) > toxicity.SIGNIFICANCE_SE_MULTIPLE * se
        )
        entries.append(
            {
                "effluent_pct": float(row["effluent_pct"]),
                "replicates": int(row["replicates"]),
                "mean_response": mean,
                "sd_response": float(row["sd_response"]),
                "inhibition_pct": round(inhibition, 3),
                "significant": significant,
            }
        )
    return entries


def _interpolate_50(entries: list[Row]) -> float | None:
    """Effluent % at 50% inhibition, first crossing, linear in %."""
    previous_pct, previous_inhibition = 0.0, 0.0
    for entry in entries:
        pct = float(entry["effluent_pct"])
        inhibition = float(entry["inhibition_pct"])
        if inhibition >= 50.0:
            span = inhibition - previous_inhibition
            if span <= 0:
                return round(pct, 3)
            fraction = (50.0 - previous_inhibition) / span
            return round(previous_pct + fraction * (pct - previous_pct), 3)
        previous_pct, previous_inhibition = pct, inhibition
    return None


def _noec_loec(entries: list[Row]) -> tuple[float | None, float | None]:
    significant = [float(e["effluent_pct"]) for e in entries if e["significant"]]
    if not significant:
        return (float(entries[-1]["effluent_pct"]) if entries else None), None
    loec = min(significant)
    below = [
        float(e["effluent_pct"])
        for e in entries
        if float(e["effluent_pct"]) < loec and not e["significant"]
    ]
    return (max(below) if below else None), loec
