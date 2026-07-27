"""Coded CCTV defect observations on surveyed pipe segments.

Surveys, the defect code catalogue and grading rules stay in
``cctv``; this module records the individual defect observations
against a survey and grades a segment from its latest survey.
"""

from __future__ import annotations

from settlepoint import entities, specs
from settlepoint.cctv import CATEGORIES, DEFECT_CODES, list_surveys
from settlepoint.entity_shapes import Row
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

DEFECT_REGISTRY = entities.Registry("cctv_defects", "CCTV defect", "cctv_defect")


def add_defect(
    store: Store,
    actor: str | None,
    code: str,
    survey_code: str,
    defect_code: str,
    chainage_m: float,
    *,
    clock_position: int | None = None,
    extent_pct: float | None = None,
    note: str = "",
) -> Row:
    """Record one coded defect observation at a chainage.

    Chainage is metres from the survey start manhole in the survey
    direction; clock position 12 is the crown, 6 the invert.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    checked = defect_code.strip().upper()
    if checked not in DEFECT_CODES:
        raise invalid("defect_code", f"must be one of {', '.join(DEFECT_CODES)}")
    category, severity, _description = DEFECT_CODES[checked]
    chainage = specs.require_non_negative(chainage_m, "chainage_m")
    clock = (
        specs.require_int_between(clock_position, "clock_position", 1, 12)
        if clock_position is not None
        else None
    )
    extent = None
    if extent_pct is not None:
        extent = specs.require_non_negative(extent_pct, "extent_pct")
        if extent > 100:
            raise invalid("extent_pct", "must not exceed 100")
    with store.transaction():
        survey = store.fetch_code("cctv_surveys", "CCTV survey", survey_code)
        if survey["status"] == "abandoned":
            raise conflict("an abandoned survey cannot take defect observations")
        if chainage > float(survey["surveyed_length_m"]):
            raise invalid("chainage_m", "beyond the surveyed length")
        return entities.create_entity(
            store,
            actor,
            DEFECT_REGISTRY,
            code,
            {
                "survey_code": survey["code"],
                "defect_code": checked,
                "category": category,
                "severity": severity,
                "chainage_m": chainage,
                "clock_position": clock,
                "extent_pct": extent,
                "note": specs.optional_text(note, "note"),
            },
            get_defect,
            audit_detail=f"survey={survey['code']} defect={checked}",
        )


def get_defect(store: Store, code: str) -> Row:
    row = store.fetch_code("cctv_defects", "CCTV defect", code)
    return {**row, "description": DEFECT_CODES[str(row["defect_code"])][2]}


def list_defects(
    store: Store,
    survey_code: str | None = None,
    pipe_code: str | None = None,
    category: str | None = None,
    min_severity: int | None = None,
) -> list[Row]:
    """Defect observations in chainage order, worst filters optional."""
    survey = specs.optional_code(survey_code, "survey")
    pipe = specs.optional_code(pipe_code, "pipe")
    checked_category = specs.optional_choice(category, CATEGORIES, "category")
    floor = (
        specs.require_int_between(min_severity, "min_severity", 1, 5)
        if min_severity is not None
        else None
    )
    rows = store.query_all(
        "SELECT d.*, s.pipe_code AS pipe_code, s.surveyed_on AS surveyed_on"
        " FROM cctv_defects d JOIN cctv_surveys s ON s.code = d.survey_code"
        " WHERE (? IS NULL OR d.survey_code = ?) AND (? IS NULL OR s.pipe_code = ?)"
        " AND (? IS NULL OR d.category = ?) AND (? IS NULL OR d.severity >= ?)"
        " ORDER BY s.surveyed_on DESC, d.chainage_m, d.code",
        (survey, survey, pipe, pipe, checked_category, checked_category, floor, floor),
    )
    return [{**row, "description": DEFECT_CODES[str(row["defect_code"])][2]} for row in rows]


def segment_grade(store: Store, pipe_code: str) -> Row:
    """Condition grade and rehabilitation advice from the latest survey."""
    pipe = store.fetch_code("pipe_segments", "pipe segment", pipe_code)
    surveys = list_surveys(store, pipe_code=str(pipe["code"]))
    usable = [survey for survey in surveys if survey["status"] != "abandoned"]
    base: Row = {
        "pipe_code": pipe["code"],
        "catchment_code": pipe["catchment_code"],
        "pipe_length_m": pipe["length_m"],
        "diameter_mm": pipe["diameter_mm"],
        "material": pipe["material"],
        "pipe_status": pipe["status"],
        "surveys": len(surveys),
    }
    if not usable:
        return {
            **base,
            "latest_survey_code": None,
            "surveyed_on": None,
            "structural_grade": None,
            "service_grade": None,
            "overall_grade": None,
            "recommendation": {
                "action": "survey_first",
                "urgency": "planned",
                "rationale": "no usable CCTV survey on record",
            },
            "partial": True,
        }
    latest = usable[0]
    return {
        **base,
        "latest_survey_code": latest["code"],
        "surveyed_on": latest["surveyed_on"],
        "coverage_pct": latest["coverage_pct"],
        "defects": latest["defects"],
        "structural_grade": latest["structural_grade"],
        "service_grade": latest["service_grade"],
        "overall_grade": latest["overall_grade"],
        "recommendation": latest["recommendation"],
        "partial": latest["status"] != "complete",
    }
