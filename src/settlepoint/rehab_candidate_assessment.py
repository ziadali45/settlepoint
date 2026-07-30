"""Pipe assessment model behind rehabilitation candidates.

The score is a stated weighted sum of four inputs, each reported
beside the total: condition grade 35 (the worse of the latest
pipe inspection and the latest usable CCTV overall grade),
criticality 20 and consequence of failure 25 (engineer-graded
1-5 with a written basis, or the stated derivations), and
hydraulic deficiency 20 (peak dry-weather flow against Manning
full-bore capacity, flat pipes floored). A pipe with no condition
evidence scores zero for condition and is flagged unassessed,
never treated as sound. Recording and ranking candidates lives
in ``rehab_candidates``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import cctv_defects, hydraulics, network, network_assets, specs
from settlepoint.errors import invalid
from settlepoint.rehab_scoring import (
    DEFICIENCY_FULL_PCT,
    DEFICIENCY_START_PCT,
    FLAT_DEFICIENCY_FLOOR_PCT,
    WEIGHTS,
    estimate_cost_cents,
    recommend_method,
    score_band,
    score_components,
    total_score,
)
from settlepoint.store import Store

Row = dict[str, Any]


def _condition_evidence(store: Store, pipe_code: str) -> tuple[int | None, str, Row]:
    """Worst latest grade across inspections and CCTV, with source."""
    inspection = store.query_one(
        "SELECT code, inspected_on, condition_grade FROM pipe_inspections"
        " WHERE pipe_code = ? ORDER BY inspected_on DESC, code DESC LIMIT 1",
        (pipe_code,),
    )
    segment = cctv_defects.segment_grade(store, pipe_code)
    cctv_grade = segment["overall_grade"]
    detail: Row = {
        "latest_inspection_code": inspection["code"] if inspection else None,
        "latest_inspection_grade": inspection["condition_grade"] if inspection else None,
        "latest_inspection_on": inspection["inspected_on"] if inspection else None,
        "latest_cctv_code": segment["latest_survey_code"],
        "latest_cctv_grade": cctv_grade,
        "latest_cctv_on": segment["surveyed_on"],
    }
    grades = [
        int(value) for value in (detail["latest_inspection_grade"], cctv_grade) if value is not None
    ]
    if not grades:
        return None, "none", detail
    if detail["latest_inspection_grade"] is not None and cctv_grade is not None:
        source = "both"
    elif cctv_grade is not None:
        source = "cctv"
    else:
        source = "inspection"
    return max(grades), source, detail


def _derived_criticality(pipe: Row, population_equivalent: int) -> int:
    """Trunk size and served population stand in for judgement."""
    diameter = int(pipe["diameter_mm"])
    if diameter >= 900 or population_equivalent >= 50_000:
        return 5
    if diameter >= 600 or population_equivalent >= 20_000:
        return 4
    if diameter >= 375 or population_equivalent >= 5_000:
        return 3
    return 2 if diameter >= 225 else 1


def _derived_consequence(store: Store, pipe: Row) -> tuple[int, int]:
    """Diameter plus catchment overflow history, graded 1-5."""
    diameter = int(pipe["diameter_mm"])
    grade = 5 if diameter >= 900 else 4 if diameter >= 600 else 3 if diameter >= 375 else 2
    if diameter < 225:
        grade = 1
    row = store.query_one_required(
        "SELECT COUNT(*) AS n FROM overflow_events WHERE catchment_code = ? AND status != 'open'",
        (pipe["catchment_code"],),
    )
    overflows = int(row["n"])
    if overflows >= 5:
        grade = min(5, grade + 1)
    return grade, overflows


def hydraulic_deficiency(store: Store, pipe: Row) -> Row:
    """Peak-DWF utilisation of full-bore capacity as a deficiency.

    The catchment peak dry-weather flow is the same estimate
    ``hydraulics.catchment_capacity`` uses; a pipe whose capacity
    is under it surcharges before rain. Deficiency scores from
    70% utilisation to full at 100%, floored for flat pipes, and
    an adverse gradient is wholly deficient.
    """
    catchment = network.get_catchment(store, str(pipe["catchment_code"]))
    population = int(catchment["population_equivalent"])
    peak_dwf = population * hydraulics.PER_CAPITA_FLOW_L_D / 1000.0 * hydraulics.PEAK_FACTOR
    gradient = float(pipe["gradient_pct"])
    if gradient <= 0:
        return {
            "capacity_m3d": 0.0,
            "peak_dwf_m3d": round(peak_dwf, 2),
            "peak_utilisation_pct": None,
            "deficiency_pct": 100.0,
            "flat": True,
            "population_equivalent": population,
        }
    capacity = hydraulics.manning_full_bore(
        int(pipe["diameter_mm"]), gradient, hydraulics.ROUGHNESS_N[str(pipe["material"])]
    )
    utilisation = 100.0 * peak_dwf / float(capacity["capacity_m3d"]) if peak_dwf else 0.0
    span = DEFICIENCY_FULL_PCT - DEFICIENCY_START_PCT
    deficiency = min(100.0, max(0.0, (utilisation - DEFICIENCY_START_PCT) * 100.0 / span))
    flat = gradient < network_assets.MIN_GRADIENT_PCT
    if flat:
        deficiency = max(deficiency, FLAT_DEFICIENCY_FLOOR_PCT)
    return {
        "capacity_m3d": capacity["capacity_m3d"],
        "velocity_ms": capacity["velocity_ms"],
        "peak_dwf_m3d": round(peak_dwf, 2),
        "peak_utilisation_pct": round(utilisation, 2),
        "deficiency_pct": round(deficiency, 2),
        "flat": flat,
        "population_equivalent": population,
    }


def assess_pipe(
    store: Store,
    pipe_code: str,
    *,
    criticality: int | None = None,
    consequence: int | None = None,
    hydraulic_deficiency_pct: float | None = None,
    as_of: str | None = None,
) -> Row:
    """Score one pipe from live evidence without recording it.

    Criticality and consequence default to the stated derivations
    and say so; an engineer-supplied grade replaces the derived
    one. A supplied hydraulic deficiency likewise replaces the
    capacity-derived figure, for pipes with a modelled shortfall
    the catchment estimate cannot see.
    """
    pipe = network_assets.get_pipe(store, pipe_code)
    reference = specs.as_of_day(as_of)
    grade, source, evidence = _condition_evidence(store, str(pipe["code"]))
    hydraulic = hydraulic_deficiency(store, pipe)
    derived_criticality = _derived_criticality(pipe, int(hydraulic["population_equivalent"]))
    derived_consequence, overflows = _derived_consequence(store, pipe)
    used_criticality = (
        specs.require_condition_grade(criticality, "criticality")
        if criticality is not None
        else derived_criticality
    )
    used_consequence = (
        specs.require_condition_grade(consequence, "consequence")
        if consequence is not None
        else derived_consequence
    )
    if hydraulic_deficiency_pct is None:
        deficiency = float(hydraulic["deficiency_pct"])
    else:
        deficiency = specs.require_non_negative(
            hydraulic_deficiency_pct, "hydraulic_deficiency_pct"
        )
        if deficiency > 100:
            raise invalid("hydraulic_deficiency_pct", "must not exceed 100")
    components = score_components(grade, used_criticality, used_consequence, deficiency)
    score = total_score(components)
    method = recommend_method(grade, int(pipe["diameter_mm"]), str(pipe["status"]))
    return {
        "pipe_code": pipe["code"],
        "catchment_code": pipe["catchment_code"],
        "diameter_mm": pipe["diameter_mm"],
        "length_m": pipe["length_m"],
        "material": pipe["material"],
        "pipe_status": pipe["status"],
        "as_of": reference.isoformat(),
        "condition_grade": grade,
        "condition_source": source,
        "evidence": evidence,
        "criticality": used_criticality,
        "criticality_derived": criticality is None,
        "consequence": used_consequence,
        "consequence_derived": consequence is None,
        "catchment_overflows": overflows,
        "hydraulic": hydraulic,
        "hydraulic_deficiency_pct": round(deficiency, 2),
        "hydraulic_derived": hydraulic_deficiency_pct is None,
        "weights": WEIGHTS,
        "components": components,
        "score": score,
        "band": score_band(score),
        "recommended_method": method,
        "estimated_cost_cents": estimate_cost_cents(
            method, int(pipe["diameter_mm"]), float(pipe["length_m"])
        ),
        "assessed": grade is not None,
        "partial": grade is None or int(hydraulic["population_equivalent"]) == 0,
    }
