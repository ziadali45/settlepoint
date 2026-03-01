"""Rehabilitation candidate scoring from condition evidence.

``rehab`` ranks every pipe from whatever evidence exists; this
module records a deliberate candidate assessment per pipe so a
programme decision can be audited later. The score is a stated
weighted sum of four inputs, each reported beside the total:
condition grade 35 (the worse of the latest pipe inspection and
the latest usable CCTV overall grade), criticality 20 and
consequence of failure 25 (engineer-graded 1-5 with a written
basis), and hydraulic deficiency 20 (peak dry-weather flow
against Manning full-bore capacity, flat pipes floored). A pipe
with no condition evidence scores zero for condition and is
flagged unassessed, never treated as sound.
"""

from __future__ import annotations

from typing import Any

from settlepoint import cctv, hydraulics, network, network_assets
from settlepoint.store import Store

Row = dict[str, Any]
METHODS = ("patch", "lining", "replacement")
CONDITION_SOURCES = ("inspection", "cctv", "both", "none")
WEIGHTS = {"condition": 35.0, "criticality": 20.0, "consequence": 25.0, "hydraulic": 20.0}
# Utilisation at which hydraulic deficiency starts to score, and
# the utilisation at which it scores in full.
DEFICIENCY_START_PCT = 70.0
DEFICIENCY_FULL_PCT = 100.0
# A flat or adverse pipe cannot self-cleanse however large it is,
# so its deficiency is floored at this share.
FLAT_DEFICIENCY_FLOOR_PCT = 50.0
# Indicative cost per metre by method and diameter band, USD cents.
# A patch repairs a local defect, so it is costed over at most
# PATCH_MAX_LENGTH_M metres however long the host pipe is.
PATCH_MAX_LENGTH_M = 20.0
_COST_BANDS: dict[str, tuple[tuple[int, int], ...]] = {
    "patch": ((225, 18_000), (450, 26_000), (900, 40_000), (10_000, 65_000)),
    "lining": ((225, 45_000), (450, 70_000), (900, 120_000), (10_000, 220_000)),
    "replacement": ((225, 90_000), (450, 150_000), (900, 260_000), (10_000, 480_000)),
}
# Design life and typical bore change per method, used to seed
# method-selection options with stated starting values.
METHOD_PROFILES: dict[str, dict[str, Any]] = {
    "patch": {"design_life_years": 25, "capacity_change_pct": 0.0, "disruption": 1},
    "lining": {"design_life_years": 50, "capacity_change_pct": -5.0, "disruption": 2},
    "replacement": {"design_life_years": 100, "capacity_change_pct": 10.0, "disruption": 5},
}


def cost_per_metre_cents(method: str, diameter_mm: int) -> int:
    for limit, cents in _COST_BANDS[method]:
        if diameter_mm <= limit:
            return cents
    return _COST_BANDS[method][-1][1]


def estimate_cost_cents(method: str, diameter_mm: int, length_m: float) -> int:
    """Indicative scheme cost; patches cost a local repair length."""
    costed = min(length_m, PATCH_MAX_LENGTH_M) if method == "patch" else length_m
    return round(costed * cost_per_metre_cents(method, diameter_mm))


def recommend_method(condition_grade: int | None, diameter_mm: int, pipe_status: str) -> str:
    """First-pass method from condition alone; options refine it.

    A collapsed or grade-5 pipe is replaced, grade 4 is lined
    unless the bore is trunk-sized (where lining plant and bypass
    pumping approach replacement cost), grade 3 is patched, and
    anything sounder still names patch as the least intervention
    if a scheme is raised for other reasons.
    """
    if pipe_status == "collapsed" or condition_grade == 5:
        return "replacement"
    if condition_grade == 4:
        return "replacement" if diameter_mm >= 1200 else "lining"
    if condition_grade == 3:
        return "patch"
    return "patch"


def score_components(
    condition_grade: int | None, criticality: int, consequence: int, hydraulic_deficiency_pct: float
) -> dict[str, float]:
    """The four weighted components, each rounded for reporting."""
    condition = (condition_grade - 1) / 4.0 * WEIGHTS["condition"] if condition_grade else 0.0
    return {
        "condition": round(condition, 2),
        "criticality": round((criticality - 1) / 4.0 * WEIGHTS["criticality"], 2),
        "consequence": round((consequence - 1) / 4.0 * WEIGHTS["consequence"], 2),
        "hydraulic": round(hydraulic_deficiency_pct / 100.0 * WEIGHTS["hydraulic"], 2),
    }


def score_band(score: float) -> str:
    if score >= 70:
        return "critical"
    if score >= 50:
        return "high"
    return "medium" if score >= 30 else "low"


def total_score(components: dict[str, float]) -> float:
    return round(sum(components.values()), 2)


def _condition_evidence(store: Store, pipe_code: str) -> tuple[int | None, str, Row]:
    """Worst latest grade across inspections and CCTV, with source."""
    inspection = store.query_one(
        "SELECT code, inspected_on, condition_grade FROM pipe_inspections"
        " WHERE pipe_code = ? ORDER BY inspected_on DESC, code DESC LIMIT 1",
        (pipe_code,),
    )
    segment = cctv.segment_grade(store, pipe_code)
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
