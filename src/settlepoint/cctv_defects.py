"""Coded CCTV defect observations on surveyed pipe segments.

Surveys, the defect code catalogue and grading rules stay in
``cctv``; this module records the individual defect observations
against a survey and grades a segment from its latest survey.
"""

from __future__ import annotations

from settlepoint import entities, specs
from settlepoint.cctv import CATEGORIES, DEFECT_CODES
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
