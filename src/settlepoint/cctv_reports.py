"""CCTV reporting: coverage, summary, trend and plant ranking.

Coverage is length-weighted: for each pipe the longest usable
survey in the window counts once, so re-surveying one short pipe
cannot inflate the figure. Grades come from ``cctv`` so reporting
and segment advice can never disagree.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from settlepoint import cctv, plants, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]


def cctv_coverage(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Share of the plant's sewer length surveyed in the window."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    pipes = store.query_one_required(
        "SELECT COUNT(*) AS pipes, COALESCE(SUM(p.length_m), 0) AS pipe_length_m"
        " FROM pipe_segments p JOIN catchments c ON c.code = p.catchment_code"
        " WHERE c.plant_code = ? AND p.status <> 'abandoned'",
        (plant["code"],),
    )
    surveyed = store.query_all(
        "SELECT s.pipe_code AS pipe_code, MAX(s.surveyed_length_m) AS surveyed_m"
        " FROM cctv_surveys s JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE c.plant_code = ? AND s.status <> 'abandoned'"
        " AND s.surveyed_on BETWEEN ? AND ? GROUP BY s.pipe_code",
        (plant["code"], start, end),
    )
    surveyed_m = round(sum(float(row["surveyed_m"]) for row in surveyed), 3)
    total_m = round(float(pipes["pipe_length_m"]), 3)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "pipes": int(pipes["pipes"]),
        "pipe_length_m": total_m,
        "pipes_surveyed": len(surveyed),
        "surveyed_length_m": surveyed_m,
        "coverage_pct": ranking.pct(surveyed_m, total_m),
        "pipe_coverage_pct": ranking.pct(len(surveyed), int(pipes["pipes"])),
        "partial": int(pipes["pipes"]) == 0,
    }


def cctv_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Survey volume, grades, defect mix and advice for one plant."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    surveys = [
        survey
        for survey in cctv.list_surveys(
            store, plant_code=str(plant["code"]), since=start, until=end
        )
        if survey["status"] != "abandoned"
    ]
    defects = store.query_all(
        "SELECT d.defect_code AS defect_code, d.category AS category,"
        " COUNT(*) AS n FROM cctv_defects d"
        " JOIN cctv_surveys s ON s.code = d.survey_code"
        " JOIN pipe_segments p ON p.code = s.pipe_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE c.plant_code = ? AND s.status <> 'abandoned'"
        " AND s.surveyed_on BETWEEN ? AND ?"
        " GROUP BY d.defect_code, d.category ORDER BY n DESC, d.defect_code",
        (plant["code"], start, end),
    )
    grades = Counter(int(survey["overall_grade"]) for survey in surveys)
    actions = Counter(str(survey["recommendation"]["action"]) for survey in surveys)
    coverage = cctv_coverage(store, str(plant["code"]), start, end)
    total_defects = sum(int(survey["defects"]) for survey in surveys)
    surveyed_m = sum(float(survey["surveyed_length_m"]) for survey in surveys)
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "surveys": len(surveys),
        "complete_surveys": sum(1 for s in surveys if s["status"] == "complete"),
        "partial_surveys": sum(1 for s in surveys if s["status"] == "partial"),
        "surveyed_length_m": round(surveyed_m, 3),
        "defects": total_defects,
        "defects_per_100m": round(100.0 * total_defects / surveyed_m, 2) if surveyed_m else None,
        "avg_overall_grade": (
            round(sum(int(s["overall_grade"]) for s in surveys) / len(surveys), 2)
            if surveys
            else None
        ),
        "grade_distribution": {str(grade): grades.get(grade, 0) for grade in range(1, 6)},
        "recommendations": dict(sorted(actions.items())),
        "worst_defect_codes": [
            {
                "defect_code": row["defect_code"],
                "category": row["category"],
                "observations": int(row["n"]),
            }
            for row in defects[:5]
        ],
        "coverage_pct": coverage["coverage_pct"],
        "pipes_surveyed": coverage["pipes_surveyed"],
        "pipes": coverage["pipes"],
        "partial": not surveys,
    }


def cctv_trend(store: Store, plant_code: str) -> Row:
    """Monthly survey volume, defect density and average grade."""
    plant = plants.get_plant(store, plant_code)
    surveys = [
        survey
        for survey in cctv.list_surveys(store, plant_code=str(plant["code"]))
        if survey["status"] != "abandoned"
    ]
    by_month: dict[str, list[Row]] = {}
    for survey in surveys:
        by_month.setdefault(str(survey["surveyed_on"])[:7], []).append(survey)
    months: list[Row] = []
    for month in sorted(by_month):
        rows = by_month[month]
        length = sum(float(row["surveyed_length_m"]) for row in rows)
        defects = sum(int(row["defects"]) for row in rows)
        months.append(
            {
                "month": month,
                "surveys": len(rows),
                "surveyed_length_m": round(length, 3),
                "defects": defects,
                "defects_per_100m": round(100.0 * defects / length, 2) if length else None,
                "avg_overall_grade": round(
                    sum(int(row["overall_grade"]) for row in rows) / len(rows), 2
                ),
            }
        )
    worst = max(months, key=lambda item: float(item["avg_overall_grade"]), default=None)
    best = min(months, key=lambda item: float(item["avg_overall_grade"]), default=None)
    return {
        "plant_code": plant["code"],
        "months": months,
        "worst_month": worst["month"] if worst else None,
        "best_month": best["month"] if best else None,
        "partial": not months,
    }


def compare_cctv(store: Store, since: str, until: str) -> Row:
    """Rank plants by CCTV coverage over a shared period."""
    return ranking.compare_plants(
        store, since, until, cctv_summary, "coverage_pct", "best_coverage"
    )
