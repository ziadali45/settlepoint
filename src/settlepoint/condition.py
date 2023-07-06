"""Asset condition grading and remaining-life estimation.

Inspectors grade assets 1 (like new) to 5 (failed/unsafe). A single
grade says where an asset is; the series of grades says how fast it
is getting worse. Remaining life fits a least-squares line through
the grade history and projects when it crosses the intervention
threshold (grade 4), reporting the fit quality so a projection from
two noisy points is visibly weaker than one from a decade of
inspections. Assets with too little history are flagged partial
instead of being assigned a fictional life.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from settlepoint import assets, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

INTERVENTION_GRADE = 4.0
GRADE_LABELS = {1: "excellent", 2: "good", 3: "fair", 4: "poor", 5: "failed"}


def record_assessment(
    store: Store,
    actor: str | None,
    code: str,
    asset_code: str,
    assessed_on: str,
    grade: int,
    *,
    inspector: str = "",
    notes: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on")
    if isinstance(grade, bool) or not isinstance(grade, int) or not 1 <= grade <= 5:
        raise invalid("grade", "must be a whole number from 1 to 5")
    with store.transaction():
        asset = assets.get_asset(store, asset_code)
        if store.exists("condition_assessments", code):
            raise duplicate("condition assessment", code)
        store.execute(
            "INSERT INTO condition_assessments (code, asset_code, assessed_on,"
            " grade, inspector, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                asset["code"],
                day.isoformat(),
                grade,
                inspector.strip(),
                notes.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "assess", "asset", str(asset["code"]), f"grade={grade}")
    return get_assessment(store, code)


def get_assessment(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("condition_assessments", "condition assessment", code)
    row["grade_label"] = GRADE_LABELS[int(row["grade"])]
    return row


def list_assessments(store: Store, asset_code: str) -> list[dict[str, Any]]:
    asset = assets.get_asset(store, asset_code)
    rows = store.query_all(
        "SELECT * FROM condition_assessments WHERE asset_code = ? ORDER BY assessed_on, code",
        (asset["code"],),
    )
    for row in rows:
        row["grade_label"] = GRADE_LABELS[int(row["grade"])]
    return rows


def _linear_fit(points: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Least-squares slope/intercept and R^2 for (x, y) points."""
    count = len(points)
    mean_x = sum(x for x, _ in points) / count
    mean_y = sum(y for _, y in points) / count
    sxx = sum((x - mean_x) ** 2 for x, _ in points)
    if sxx == 0:
        return 0.0, mean_y, 0.0
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / sxx
    intercept = mean_y - slope * mean_x
    ss_tot = sum((y - mean_y) ** 2 for _, y in points)
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in points)
    r_squared = 1.0 - ss_res / ss_tot if ss_tot else 1.0
    return slope, intercept, r_squared


def remaining_life(store: Store, asset_code: str, as_of: str | None = None) -> dict[str, Any]:
    """Project when the grade trend crosses the intervention threshold."""
    asset = assets.get_asset(store, asset_code)
    history = list_assessments(store, str(asset["code"]))
    day = specs.as_of_day(as_of)
    base: dict[str, Any] = {
        "asset_code": asset["code"],
        "assessments": len(history),
        "latest_grade": int(history[-1]["grade"]) if history else None,
        "latest_grade_label": history[-1]["grade_label"] if history else None,
        "intervention_grade": INTERVENTION_GRADE,
        "as_of": day.isoformat(),
    }
    if len(history) < 2:
        return {
            **base,
            "degradation_per_year": None,
            "fit_r_squared": None,
            "projected_intervention_on": None,
            "remaining_years": None,
            "partial": True,
        }
    first = date.fromisoformat(str(history[0]["assessed_on"]))
    points = [
        ((date.fromisoformat(str(row["assessed_on"])) - first).days / 365.25, float(row["grade"]))
        for row in history
    ]
    slope, intercept, r_squared = _linear_fit(points)
    projected_on = None
    remaining_years = None
    if slope > 0:
        years_from_first = (INTERVENTION_GRADE - intercept) / slope
        projected = first + timedelta(days=round(years_from_first * 365.25))
        projected_on = projected.isoformat()
        remaining_years = round((projected - day).days / 365.25, 2)
    return {
        **base,
        "degradation_per_year": round(slope, 4),
        "fit_r_squared": round(r_squared, 4),
        "projected_intervention_on": projected_on,
        "remaining_years": remaining_years,
        "already_past_threshold": bool(history and int(history[-1]["grade"]) >= INTERVENTION_GRADE),
        "partial": False,
    }


def condition_overview(store: Store, plant_code: str | None = None) -> dict[str, Any]:
    """Latest grade per asset, worst first, with intervention list."""
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT a.code AS asset_code, a.plant_code, a.name,"
        " (SELECT grade FROM condition_assessments c WHERE c.asset_code = a.code"
        "  ORDER BY c.assessed_on DESC, c.code DESC LIMIT 1) AS latest_grade,"
        " (SELECT MAX(assessed_on) FROM condition_assessments c"
        "  WHERE c.asset_code = a.code) AS last_assessed_on"
        " FROM assets a WHERE (? IS NULL OR a.plant_code = ?)"
        " ORDER BY latest_grade DESC, a.code",
        (plant, plant),
    )
    assessed = [row for row in rows if row["latest_grade"] is not None]
    return {
        "plant_code": plant,
        "assets": len(rows),
        "assessed": len(assessed),
        "unassessed": len(rows) - len(assessed),
        "poor_or_failed": [row["asset_code"] for row in assessed if int(row["latest_grade"]) >= 4],
        "by_grade": {
            str(grade): sum(1 for row in assessed if int(row["latest_grade"]) == grade)
            for grade in GRADE_LABELS
        },
        "rows": rows,
    }
