"""Sewer CCTV surveys and coded defect observations.

The defect code table below is this system's own internal coding:
each code carries a category (structural or service) and a severity
grade from 1 (sound) to 5 (failed). A segment grade is the worst
severity seen in the category, raised by one (capped at 5) when
three or more defects grade 4 or worse, because clustered severe
defects fail sooner than a single one. Pipe condition inspections
stay in ``network_events`` and lining delivery in ``lining``; this
module owns the survey evidence behind those decisions.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
DIRECTIONS = ("downstream", "upstream")
SURVEY_STATUSES = ("complete", "partial", "abandoned")
CATEGORIES = ("structural", "service")
# code -> (category, severity, description); internal table, see above.
DEFECT_CODES: dict[str, tuple[str, int, str]] = {
    "CRK": ("structural", 2, "crack in pipe wall"),
    "FRC": ("structural", 3, "fracture with visible displacement"),
    "BRK": ("structural", 4, "broken pipe wall, pieces in place"),
    "COL": ("structural", 5, "collapsed section"),
    "DEF": ("structural", 3, "deformation of cross-section"),
    "JOD": ("structural", 3, "joint displaced from alignment"),
    "JOP": ("structural", 2, "open joint gap"),
    "HOL": ("structural", 4, "hole in pipe wall"),
    "SUR": ("structural", 2, "surface damage or spalling"),
    "ROO": ("service", 3, "root ingress"),
    "DEP": ("service", 2, "deposits on invert"),
    "OBS": ("service", 4, "obstruction reducing bore"),
    "INF": ("service", 3, "infiltration through wall or joint"),
    "GRE": ("service", 2, "grease build-up"),
    "DEB": ("service", 2, "loose debris"),
    "CON": ("service", 3, "protruding lateral connection"),
}
SURVEY_REGISTRY = entities.Registry("cctv_surveys", "CCTV survey", "cctv_survey")
DEFECT_REGISTRY = entities.Registry("cctv_defects", "CCTV defect", "cctv_defect")


def defect_catalogue() -> list[Row]:
    """The internal defect code table, structural codes first."""
    return [
        {"code": code, "category": category, "severity": severity, "description": text}
        for code, (category, severity, text) in sorted(
            DEFECT_CODES.items(), key=lambda item: (item[1][0] != "structural", item[0])
        )
    ]


def category_grade(severities: list[int]) -> int:
    """Worst severity, bumped for three or more severe defects."""
    if not severities:
        return 1
    grade = max(severities)
    if sum(1 for severity in severities if severity >= 4) >= 3:
        grade = min(5, grade + 1)
    return grade


def recommendation(structural_grade: int, service_grade: int) -> Row:
    """Rehabilitation rule tied to the segment grades."""
    if structural_grade >= 5:
        return {
            "action": "replacement",
            "urgency": "immediate",
            "rationale": "structural grade 5: section has failed",
        }
    if structural_grade == 4:
        return {
            "action": "lining",
            "urgency": "planned",
            "rationale": "structural grade 4: line before failure",
        }
    if service_grade >= 4:
        return {
            "action": "cleaning_jetting",
            "urgency": "urgent",
            "rationale": "service grade 4+: bore is compromised",
        }
    if service_grade == 3:
        return {
            "action": "cleaning_jetting",
            "urgency": "planned",
            "rationale": "service grade 3: clean and re-survey",
        }
    if structural_grade == 3:
        return {
            "action": "monitor_resurvey",
            "urgency": "planned",
            "rationale": "structural grade 3: monitor within 12 months",
        }
    return {
        "action": "no_action",
        "urgency": "none",
        "rationale": "grades 1-2: no intervention required",
    }


def _grades(store: Store, survey_codes: list[str]) -> dict[str, Row]:
    """Grades and defect counts per survey from one grouped query."""
    result: dict[str, Row] = {}
    if not survey_codes:
        return result
    marks = ", ".join("?" for _ in survey_codes)
    rows = store.query_all(
        "SELECT survey_code, category, severity, COUNT(*) AS n FROM cctv_defects"
        f" WHERE survey_code IN ({marks}) GROUP BY survey_code, category, severity",
        survey_codes,
    )
    severities: dict[str, dict[str, list[int]]] = {}
    counts: dict[str, int] = {}
    for row in rows:
        survey = str(row["survey_code"])
        bucket = severities.setdefault(survey, {"structural": [], "service": []})
        bucket[str(row["category"])].extend([int(row["severity"])] * int(row["n"]))
        counts[survey] = counts.get(survey, 0) + int(row["n"])
    for survey in survey_codes:
        bucket = severities.get(survey, {"structural": [], "service": []})
        structural = category_grade(bucket["structural"])
        service = category_grade(bucket["service"])
        result[survey] = {
            "defects": counts.get(survey, 0),
            "structural_defects": len(bucket["structural"]),
            "service_defects": len(bucket["service"]),
            "structural_grade": structural,
            "service_grade": service,
            "overall_grade": max(structural, service),
            "recommendation": recommendation(structural, service),
        }
    return result


_SURVEY_SELECT = (
    "SELECT s.*, p.catchment_code AS catchment_code, c.plant_code AS plant_code,"
    " p.length_m AS pipe_length_m, p.diameter_mm AS diameter_mm,"
    " p.material AS material FROM cctv_surveys s"
    " JOIN pipe_segments p ON p.code = s.pipe_code"
    " JOIN catchments c ON c.code = p.catchment_code"
)


def _survey_payload(store: Store, rows: list[Row]) -> list[Row]:
    grades = _grades(store, [str(row["code"]) for row in rows])
    payloads = []
    for row in rows:
        coverage = round(100.0 * float(row["surveyed_length_m"]) / float(row["pipe_length_m"]), 1)
        payloads.append({**row, "coverage_pct": coverage, **grades[str(row["code"])]})
    return payloads


def create_survey(
    store: Store,
    actor: str | None,
    code: str,
    pipe_code: str,
    surveyed_on: str,
    surveyed_length_m: float,
    *,
    direction: str = "downstream",
    crew: str = "",
    status: str = "complete",
) -> Row:
    """Record one CCTV survey run over a pipe segment.

    A complete survey must cover at least 95% of the segment; a
    shorter run is recorded as partial so coverage stays honest.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(surveyed_on, "surveyed_on").isoformat()
    length = specs.require_positive(surveyed_length_m, "surveyed_length_m")
    checked_direction = specs.require_choice(direction, DIRECTIONS, "direction")
    checked_status = specs.require_choice(status, SURVEY_STATUSES, "status")
    with store.transaction():
        pipe = store.fetch_code("pipe_segments", "pipe segment", pipe_code)
        if pipe["status"] == "abandoned":
            raise conflict(f"pipe segment {pipe['code']} is abandoned")
        if length > float(pipe["length_m"]):
            raise invalid("surveyed_length_m", "exceeds the pipe segment length")
        if checked_status == "complete" and length < 0.95 * float(pipe["length_m"]):
            raise invalid("status", "a complete survey must cover 95% of the segment")
        return entities.create_entity(
            store,
            actor,
            SURVEY_REGISTRY,
            code,
            {
                "pipe_code": pipe["code"],
                "surveyed_on": day,
                "direction": checked_direction,
                "surveyed_length_m": length,
                "crew": specs.optional_text(crew, "crew", max_length=200),
                "status": checked_status,
            },
            get_survey,
            audit_detail=f"pipe={pipe['code']}",
        )


def get_survey(store: Store, code: str) -> Row:
    row = store.query_one(_SURVEY_SELECT + " WHERE s.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("CCTV survey", specs.require_code(code))
    return _survey_payload(store, [row])[0]


def list_surveys(
    store: Store,
    pipe_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """Surveys newest first with grades, scoped by pipe or plant."""
    pipe = specs.optional_code(pipe_code, "pipe")
    plant = specs.optional_code(plant_code, "plant")
    checked_status = specs.optional_choice(status, SURVEY_STATUSES, "status")
    window = specs.optional_date_range(since, until)
    rows = store.query_all(
        _SURVEY_SELECT + " WHERE (? IS NULL OR s.pipe_code = ?) AND (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR s.status = ?)"
        " AND (? IS NULL OR s.surveyed_on >= ?) AND (? IS NULL OR s.surveyed_on <= ?)"
        " ORDER BY s.surveyed_on DESC, s.code DESC",
        (pipe, pipe, plant, plant, checked_status, checked_status, *window),
    )
    return _survey_payload(store, rows)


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
