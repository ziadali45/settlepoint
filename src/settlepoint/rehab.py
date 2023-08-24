"""Pipe rehabilitation prioritisation scoring.

Rehabilitation budgets never cover every poor pipe, so the order of
work matters. Each in-service segment is scored from evidence the
network already holds: latest inspection condition grade, age,
material vulnerability, diameter (consequence of failure grows with
size), and overflow history in its catchment. The score is a
transparent weighted sum — every component is reported alongside
the total so an engineer can disagree with a weight, not with a
black box. Pipes with no inspection are flagged as unassessed
rather than scored as if they were sound.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store

# Relative vulnerability by material: brittle, jointed materials fail
# by infiltration and root ingress sooner than welded plastics.
MATERIAL_VULNERABILITY: dict[str, float] = {
    "clay": 0.9,
    "brick": 1.0,
    "concrete": 0.7,
    "cast_iron": 0.8,
    "steel": 0.6,
    "pvc": 0.3,
    "hdpe": 0.2,
    "other": 0.5,
}

# Indicative rehabilitation cost per metre by diameter band, USD cents.
_COST_BANDS: tuple[tuple[int, int], ...] = (
    (225, 45_000),
    (450, 70_000),
    (900, 120_000),
    (10_000, 220_000),
)


def _cost_per_metre_cents(diameter_mm: int) -> int:
    for limit, cents in _COST_BANDS:
        if diameter_mm <= limit:
            return cents
    return _COST_BANDS[-1][1]


def _pipe_rows(store: Store, catchment_code: str | None) -> list[dict[str, Any]]:
    catchment = specs.optional_code(catchment_code, "catchment")
    return store.query_all(
        "SELECT p.code, p.catchment_code, p.diameter_mm, p.length_m, p.material,"
        " p.status, p.installed_on,"
        " (SELECT i.condition_grade FROM pipe_inspections i WHERE i.pipe_code = p.code"
        "   ORDER BY i.inspected_on DESC, i.code DESC LIMIT 1) AS latest_grade,"
        " (SELECT MAX(i.inspected_on) FROM pipe_inspections i"
        "   WHERE i.pipe_code = p.code) AS last_inspected_on,"
        " (SELECT COUNT(*) FROM pipe_inspections i WHERE i.pipe_code = p.code)"
        "   AS inspections,"
        " (SELECT COUNT(*) FROM overflow_events o WHERE o.catchment_code = p.catchment_code"
        "   AND o.status != 'open') AS catchment_overflows,"
        " (SELECT COALESCE(SUM(o.estimated_volume_m3), 0) FROM overflow_events o"
        "   WHERE o.catchment_code = p.catchment_code) AS catchment_overflow_m3"
        " FROM pipe_segments p"
        " WHERE p.status = 'in_service' AND (? IS NULL OR p.catchment_code = ?)"
        " ORDER BY p.code",
        (catchment, catchment),
    )


def score_pipe(row: dict[str, Any], as_of_year: int) -> dict[str, Any]:
    """Weighted 0-100 priority score with every component exposed."""
    grade = row["latest_grade"]
    condition_points = (float(grade) - 1.0) / 4.0 * 45.0 if grade is not None else 0.0
    installed = row["installed_on"]
    if installed:
        age_years = max(0, as_of_year - int(str(installed)[:4]))
    else:
        age_years = None
    age_points = min(age_years, 100) / 100.0 * 15.0 if age_years is not None else 0.0
    material_points = MATERIAL_VULNERABILITY.get(str(row["material"]), 0.5) * 15.0
    diameter_points = min(int(row["diameter_mm"]), 1500) / 1500.0 * 10.0
    overflow_points = min(int(row["catchment_overflows"]), 10) / 10.0 * 15.0
    total = condition_points + age_points + material_points + diameter_points + overflow_points
    length = float(row["length_m"])
    cost_cents = round(length * _cost_per_metre_cents(int(row["diameter_mm"])))
    return {
        "pipe_code": row["code"],
        "catchment_code": row["catchment_code"],
        "diameter_mm": int(row["diameter_mm"]),
        "length_m": length,
        "material": row["material"],
        "installed_on": installed,
        "age_years": age_years,
        "latest_grade": grade,
        "last_inspected_on": row["last_inspected_on"],
        "inspections": int(row["inspections"]),
        "catchment_overflows": int(row["catchment_overflows"]),
        "components": {
            "condition": round(condition_points, 2),
            "age": round(age_points, 2),
            "material": round(material_points, 2),
            "diameter": round(diameter_points, 2),
            "overflows": round(overflow_points, 2),
        },
        "score": round(total, 2),
        "band": "critical"
        if total >= 70
        else "high"
        if total >= 50
        else "medium"
        if total >= 30
        else "low",
        "estimated_cost_cents": cost_cents,
        "assessed": grade is not None,
    }
