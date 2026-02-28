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
