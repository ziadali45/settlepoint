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

from settlepoint import entities
from settlepoint.store import Store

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
