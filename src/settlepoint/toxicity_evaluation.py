"""Judging one WET test: quality, LC50/EC50, NOEC/LOEC, toxic units.

The model constants live in ``toxicity`` and are restated in
every payload, so a reader never has to guess which rule
produced a verdict. Invalid tests (failed quality criteria) and
partial tests (missing control or too few dilutions) are
reported as such; neither is ever dressed up as compliant.
"""

from __future__ import annotations

import json
import math
from typing import Any

from settlepoint import entity_readings, toxicity, toxicity_tests
from settlepoint.store import Store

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
            # The previous point is below 50% by construction, so
            # the bracket always has positive width.
            fraction = (50.0 - previous_inhibition) / (inhibition - previous_inhibition)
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


def _toxic_units(
    test: Row, lc50: float | None, noec: float | None, loec: float | None, max_pct: float | None
) -> tuple[float | None, str, float | None, float | None]:
    """(toxic units, basis, proven upper bound, proven lower bound)."""
    if test["test_kind"] == "acute":
        if lc50 is not None:
            return round(100.0 / lc50, 4), "TUa=100/LC50", None, None
        bound = round(100.0 / max_pct, 4) if max_pct else None
        return None, "TUa=100/LC50", bound, None
    if noec is not None:
        return round(100.0 / noec, 4), "TUc=100/NOEC", None, None
    bound = round(100.0 / loec, 4) if loec else None
    return None, "TUc=100/NOEC", None, bound


def evaluate_row(test: Row, dilutions: list[Row]) -> Row:
    """Judge one test row against its dilution rows (pure)."""
    control = next((d for d in dilutions if float(d["effluent_pct"]) == 0.0), None)
    effluent_rows = [d for d in dilutions if float(d["effluent_pct"]) > 0.0]
    problems = _quality_problems(test, control)
    partial = control is None or len(effluent_rows) < toxicity.MIN_EFFLUENT_DILUTIONS
    if control is None:
        problems.append("control_dilution_missing")
    if len(effluent_rows) < toxicity.MIN_EFFLUENT_DILUTIONS:
        problems.append("too_few_dilutions")
    entries: list[Row] = []
    lc50 = noec = loec = None
    if control is not None and float(control["mean_response"]) > 0 and effluent_rows:
        entries = _dilution_entries(control, effluent_rows)
        lc50 = _interpolate_50(entries)
        noec, loec = _noec_loec(entries)
    max_pct = max((float(d["effluent_pct"]) for d in effluent_rows), default=None)
    units, basis, upper, lower = _toxic_units(test, lc50, noec, loec, max_pct)
    limit = float(test["tu_limit"])
    valid = not _quality_problems(test, control)
    if valid and not partial:
        if units is not None and units > limit:
            problems.append("toxic_units_above_limit")
        elif units is None and upper is not None and upper > limit:
            problems.append("toxic_units_indeterminate")
            partial = True
        elif units is None and lower is not None:
            if lower >= limit:
                problems.append("toxic_units_above_limit")
            else:
                problems.append("toxic_units_indeterminate")
                partial = True
    endpoint_label = "lc50_pct" if test["endpoint"] == "survival" else "ec50_pct"
    return {
        "test_code": test["code"],
        "programme_code": test["programme_code"],
        "plant_code": test["plant_code"],
        "species": test["species"],
        "test_kind": test["test_kind"],
        "endpoint": test["endpoint"],
        "sampled_on": test["sampled_on"],
        "status": test["status"],
        "valid": valid,
        "partial": partial,
        "control_survival_pct": float(test["control_survival_pct"]),
        "control_min_survival_pct": float(test["control_min_survival_pct"]),
        "control_cv_max_pct": toxicity.CONTROL_CV_MAX_PCT,
        "dissolved_oxygen_min_mg_l": toxicity.DISSOLVED_OXYGEN_MIN_MG_L,
        "temperature_range_c": [toxicity.TEMPERATURE_MIN_C, toxicity.TEMPERATURE_MAX_C],
        "ph_range": [toxicity.PH_MIN, toxicity.PH_MAX],
        "significance_inhibition_pct": toxicity.SIGNIFICANCE_INHIBITION_PCT,
        "significance_se_multiple": toxicity.SIGNIFICANCE_SE_MULTIPLE,
        "min_effluent_dilutions": toxicity.MIN_EFFLUENT_DILUTIONS,
        "dilutions": entries,
        endpoint_label: lc50,
        "lc50_reached": lc50 is not None,
        "noec_pct": noec,
        "loec_pct": loec,
        "toxic_units": units,
        "toxic_units_basis": basis,
        "toxic_units_upper_bound": upper,
        "toxic_units_lower_bound": lower,
        "tu_limit": limit,
        "tu_fraction_of_limit": round(units / limit, 4) if units is not None else None,
        "model": toxicity.MODEL,
        **entity_readings.verdict_fields(problems),
    }


def evaluate_test(store: Store, code: str) -> Row:
    """Evaluate one test with its dilution series."""
    test = toxicity_tests.get_test(store, code)
    return evaluate_row(test, toxicity_tests.list_dilutions(store, str(test["code"])))


def evaluated_tests(
    store: Store,
    programme_code: str | None = None,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Recorded tests evaluated in batch: one dilution query total."""
    tests = toxicity_tests.list_tests(store, programme_code, plant_code, "recorded", since, until)
    if not tests:
        return []
    bound = json.dumps([str(t["code"]) for t in tests])
    grouped: dict[str, list[Row]] = {str(t["code"]): [] for t in tests}
    for row in store.query_all(
        "SELECT * FROM toxicity_dilutions"
        " WHERE test_code IN (SELECT value FROM json_each(?))"
        " ORDER BY test_code, effluent_pct",
        (bound,),
    ):
        grouped[str(row["test_code"])].append(row)
    return [evaluate_row(test, grouped[str(test["code"])]) for test in tests]
