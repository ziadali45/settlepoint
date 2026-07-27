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

from settlepoint import cctv_defects, hydraulics, network, network_assets, queries, specs
from settlepoint.errors import conflict, duplicate, invalid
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
from settlepoint.store import Store, require_actor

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


_CANDIDATE_SELECT = (
    "SELECT c.*, p.catchment_code, p.diameter_mm, p.length_m, p.material,"
    " p.status AS pipe_status FROM rehab_candidates c"
    " JOIN pipe_segments p ON p.code = c.pipe_code"
)


def _dress_candidate(row: Row) -> Row:
    row["components"] = score_components(
        row["condition_grade"],
        int(row["criticality"]),
        int(row["consequence"]),
        float(row["hydraulic_deficiency_pct"]),
    )
    row["weights"] = WEIGHTS
    row["assessed"] = row["condition_grade"] is not None
    row["estimated_cost"] = specs.format_money(int(row["estimated_cost_cents"]))
    return row


def get_candidate(store: Store, code: str) -> Row:
    row = queries.code_row(store, _CANDIDATE_SELECT + " WHERE c.code = ?", "rehab candidate", code)
    return _dress_candidate(row)


def record_candidate(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    assessed_on: str,
    *,
    criticality: int | None = None,
    consequence: int | None = None,
    hydraulic_deficiency_pct: float | None = None,
    infiltration_l_s: float | None = None,
    basis: str = "",
) -> Row:
    """Snapshot one pipe's score as a programme-ready candidate.

    The assessed day may not precede the condition evidence it
    rests on, and a decommissioned catchment takes no new
    candidates. The written basis is required whenever an input
    overrides its derivation, so judgement is never silent.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on")
    infiltration = specs.optional_non_negative({"infiltration_l_s": infiltration_l_s})[
        "infiltration_l_s"
    ]
    overrides = any(
        value is not None for value in (criticality, consequence, hydraulic_deficiency_pct)
    )
    if overrides and not basis.strip():
        raise invalid("basis", "required when an input overrides its derivation")
    with store.transaction():
        assessment = assess_pipe(
            store,
            pipe_code,
            criticality=criticality,
            consequence=consequence,
            hydraulic_deficiency_pct=hydraulic_deficiency_pct,
            as_of=day.isoformat(),
        )
        catchment = network.get_catchment(store, str(assessment["catchment_code"]))
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        for key in ("latest_inspection_on", "latest_cctv_on"):
            evidence_on = assessment["evidence"][key]
            if evidence_on and str(evidence_on) > day.isoformat():
                raise invalid("assessed_on", "must not precede its condition evidence")
        if store.exists("rehab_candidates", code):
            raise duplicate("rehab candidate", code)
        store.insert_row(
            "rehab_candidates",
            {
                "code": code,
                "pipe_code": assessment["pipe_code"],
                "assessed_on": day.isoformat(),
                "condition_grade": assessment["condition_grade"],
                "condition_source": assessment["condition_source"],
                "criticality": assessment["criticality"],
                "consequence": assessment["consequence"],
                "hydraulic_deficiency_pct": assessment["hydraulic_deficiency_pct"],
                "infiltration_l_s": infiltration,
                "score": assessment["score"],
                "band": assessment["band"],
                "recommended_method": assessment["recommended_method"],
                "estimated_cost_cents": assessment["estimated_cost_cents"],
                "basis": specs.optional_text(basis, "basis"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "assess", "rehab_candidate", code, f"pipe={assessment['pipe_code']}")
    return get_candidate(store, code)


def list_candidates(
    store: Store, catchment_code: str | None = None, band: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(band, ("critical", "high", "medium", "low"), "band")
    rows = store.query_all(
        _CANDIDATE_SELECT
        + " WHERE (? IS NULL OR p.catchment_code = ?) AND (? IS NULL OR c.band = ?)"
        " ORDER BY c.score DESC, c.pipe_code, c.code",
        (catchment, catchment, wanted, wanted),
    )
    return [_dress_candidate(row) for row in rows]


def latest_candidates(store: Store, catchment_code: str) -> list[Row]:
    """Newest candidate per pipe in a catchment, score order."""
    catchment = network.get_catchment(store, catchment_code)
    rows = store.query_all(
        _CANDIDATE_SELECT + " WHERE p.catchment_code = ? AND c.code = ("
        " SELECT c2.code FROM rehab_candidates c2 WHERE c2.pipe_code = c.pipe_code"
        " ORDER BY c2.assessed_on DESC, c2.code DESC LIMIT 1)"
        " ORDER BY c.score DESC, c.pipe_code",
        (catchment["code"],),
    )
    return [_dress_candidate(row) for row in rows]


def candidate_ranking(store: Store, catchment_code: str, as_of: str | None = None) -> Row:
    """Latest candidates ranked, unassessed pipes named beside them."""
    reference = specs.as_of_day(as_of)
    catchment = network.get_catchment(store, catchment_code)
    ranked = [
        row
        for row in latest_candidates(store, catchment_code)
        if str(row["assessed_on"]) <= reference.isoformat()
    ]
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position
    covered = {str(row["pipe_code"]) for row in ranked}
    pipes = network_assets.list_pipes(store, str(catchment["code"]), status="in_service")
    unassessed = [str(pipe["code"]) for pipe in pipes if str(pipe["code"]) not in covered]
    by_band: dict[str, int] = {}
    for row in ranked:
        by_band[str(row["band"])] = by_band.get(str(row["band"]), 0) + 1
    return {
        "catchment_code": catchment["code"],
        "as_of": reference.isoformat(),
        "weights": WEIGHTS,
        "candidates": ranked,
        "total_candidates": len(ranked),
        "by_band": by_band,
        "unassessed_pipes": unassessed,
        "total_estimated_cost_cents": sum(int(r["estimated_cost_cents"]) for r in ranked),
        "partial": not ranked or bool(unassessed),
    }
