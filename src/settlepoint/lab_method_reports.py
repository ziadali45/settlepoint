"""Method reporting: validation health, trend and plant ranking."""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, ranking_trends, specs
from settlepoint.store import Store

Row = dict[str, Any]


def method_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Validation, QC and review health for one plant period.

    Study and QC counts fall in the period; method status and
    overdue reviews are as at the period end, so the summary reads
    as the state the period closed in.
    """
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    methods = store.query_one_required(
        "SELECT COUNT(*) AS methods,"
        " COALESCE(SUM(status = 'approved'), 0) AS approved,"
        " COALESCE(SUM(status = 'draft'), 0) AS draft,"
        " COALESCE(SUM(status = 'suspended'), 0) AS suspended,"
        " COALESCE(SUM(status <> 'retired' AND next_review_on < ?), 0)"
        " AS overdue_reviews"
        " FROM lab_methods WHERE plant_code = ?",
        (end, plant["code"]),
    )
    studies = store.query_one_required(
        "SELECT COUNT(*) AS studies,"
        " COALESCE(SUM(s.verdict = 'pass'), 0) AS passed,"
        " COALESCE(SUM(s.verdict = 'fail'), 0) AS failed,"
        " COALESCE(SUM(s.verdict = 'incomplete'), 0) AS incomplete"
        " FROM lab_validation_studies s JOIN lab_methods m ON m.code = s.method_code"
        " WHERE m.plant_code = ? AND s.studied_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    qc = store.query_one_required(
        "SELECT COUNT(*) AS qc_results,"
        " COALESCE(SUM(q.verdict = 'reject'), 0) AS qc_rejects,"
        " COALESCE(SUM(q.verdict = 'warning'), 0) AS qc_warnings"
        " FROM lab_qc_results q JOIN lab_methods m ON m.code = q.method_code"
        " WHERE m.plant_code = ? AND q.measured_on BETWEEN ? AND ?",
        (plant["code"], start, end),
    )
    budgets = store.query_one_required(
        "SELECT COUNT(*) AS budgets, AVG(b.expanded_uncertainty) AS mean_expanded"
        " FROM lab_uncertainty_budgets b JOIN lab_methods m ON m.code = b.method_code"
        " WHERE m.plant_code = ? AND b.assessed_on BETWEEN ? AND ?"
        " AND b.combined_uncertainty > 0",
        (plant["code"], start, end),
    )
    study_total = int(studies["studies"])
    qc_total = int(qc["qc_results"])
    mean_expanded = budgets["mean_expanded"]
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "methods": int(methods["methods"]),
        "approved_methods": int(methods["approved"]),
        "draft_methods": int(methods["draft"]),
        "suspended_methods": int(methods["suspended"]),
        "overdue_reviews": int(methods["overdue_reviews"]),
        "studies": study_total,
        "passing_studies": int(studies["passed"]),
        "failing_studies": int(studies["failed"]),
        "incomplete_studies": int(studies["incomplete"]),
        "validation_pass_pct": ranking.pct(int(studies["passed"]), study_total),
        "qc_results": qc_total,
        "qc_rejects": int(qc["qc_rejects"]),
        "qc_warnings": int(qc["qc_warnings"]),
        "qc_reject_pct": ranking.pct(int(qc["qc_rejects"]), qc_total),
        "uncertainty_budgets": int(budgets["budgets"]),
        "mean_expanded_uncertainty": round(float(mean_expanded), 6)
        if mean_expanded is not None
        else None,
        "partial": int(methods["methods"]) == 0 or study_total == 0,
    }


def method_trend(store: Store, plant_code: str) -> Row:
    """Monthly study pass rate and QC reject rate for one plant."""
    plant = plants.get_plant(store, plant_code)
    study_rows = store.query_all(
        "SELECT substr(s.studied_on, 1, 7) AS month, COUNT(*) AS studies,"
        " SUM(s.verdict = 'pass') AS passed"
        " FROM lab_validation_studies s JOIN lab_methods m ON m.code = s.method_code"
        " WHERE m.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    qc_rows = store.query_all(
        "SELECT substr(q.measured_on, 1, 7) AS month, COUNT(*) AS qc_results,"
        " SUM(q.verdict = 'reject') AS qc_rejects"
        " FROM lab_qc_results q JOIN lab_methods m ON m.code = q.method_code"
        " WHERE m.plant_code = ? GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months: dict[str, Row] = {}
    for row in study_rows:
        months[str(row["month"])] = {
            "month": row["month"],
            "studies": int(row["studies"]),
            "passing_studies": int(row["passed"] or 0),
            "validation_pass_pct": ranking.pct(int(row["passed"] or 0), int(row["studies"])),
            "qc_results": 0,
            "qc_rejects": 0,
            "qc_reject_pct": None,
        }
    for row in qc_rows:
        entry = months.setdefault(
            str(row["month"]),
            {
                "month": row["month"],
                "studies": 0,
                "passing_studies": 0,
                "validation_pass_pct": None,
                "qc_results": 0,
                "qc_rejects": 0,
                "qc_reject_pct": None,
            },
        )
        entry["qc_results"] = int(row["qc_results"])
        entry["qc_rejects"] = int(row["qc_rejects"] or 0)
        entry["qc_reject_pct"] = ranking.pct(int(row["qc_rejects"] or 0), int(row["qc_results"]))
    ordered = [months[name] for name in sorted(months)]
    return {
        "plant_code": plant["code"],
        "months": ordered,
        **ranking_trends.best_worst_months(ordered, "validation_pass_pct"),
    }


def compare_methods(store: Store, since: str, until: str) -> Row:
    """Rank plants by validation study pass percentage."""
    return ranking.compare_plants(
        store, since, until, method_summary, "validation_pass_pct", "best_validation"
    )
