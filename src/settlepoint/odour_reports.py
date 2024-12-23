"""Odour dispersion reports: summary, trend, plant comparison.

Runs are the evidence; these reports aggregate them per plant
and period, alongside the open complaint count from ``odour``
so modelled exceedance and lived experience sit side by side.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.store import Store

Row = dict[str, Any]


def _rounded(value: Any, digits: int = 4) -> float | None:
    return round(float(value), digits) if value is not None else None


def dispersion_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Run outcomes for one plant over a period, worst first."""
    plant = plants.get_plant(store, plant_code)
    window = specs.require_date_range(since, until)
    params = (plant["code"], *window)
    totals = store.query_one_required(
        "SELECT COUNT(*) AS runs, COALESCE(SUM(exceeds_threshold), 0) AS exceeding,"
        " MAX(predicted_ou_m3) AS worst_ou_m3, MAX(odour_hours_pct) AS worst_hours_pct,"
        " AVG(predicted_ou_m3) AS mean_ou_m3, MAX(predicted_h2s_ug_m3) AS worst_h2s"
        " FROM odour_dispersion_runs WHERE plant_code = ? AND run_on BETWEEN ? AND ?",
        params,
    )
    by_source = store.query_all(
        "SELECT r.source_code, s.name AS source_name, s.source_kind, COUNT(*) AS runs,"
        " SUM(r.exceeds_threshold) AS exceeding, MAX(r.predicted_ou_m3) AS worst_ou_m3"
        " FROM odour_dispersion_runs r JOIN odour_sources s ON s.code = r.source_code"
        " WHERE r.plant_code = ? AND r.run_on BETWEEN ? AND ?"
        " GROUP BY r.source_code ORDER BY exceeding DESC, worst_ou_m3 DESC, r.source_code",
        params,
    )
    by_receptor = store.query_all(
        "SELECT r.receptor_code, rec.name AS receptor_name, rec.receptor_kind,"
        " rec.distance_m, COUNT(*) AS runs, SUM(r.exceeds_threshold) AS exceeding,"
        " MAX(r.predicted_ou_m3) AS worst_ou_m3, MAX(r.odour_hours_pct) AS worst_hours_pct"
        " FROM odour_dispersion_runs r JOIN odour_receptors rec ON rec.code = r.receptor_code"
        " WHERE r.plant_code = ? AND r.run_on BETWEEN ? AND ?"
        " GROUP BY r.receptor_code ORDER BY exceeding DESC, worst_ou_m3 DESC, r.receptor_code",
        params,
    )
    mitigations = store.query_one_required(
        "SELECT COUNT(*) AS mitigations,"
        " COALESCE(SUM(m.status = 'active'), 0) AS active,"
        " COALESCE(SUM(m.status = 'planned'), 0) AS planned,"
        " COALESCE(SUM(m.cost_cents), 0) AS cost_cents"
        " FROM odour_mitigations m JOIN odour_sources s ON s.code = m.source_code"
        " WHERE s.plant_code = ?",
        (plant["code"],),
    )
    complaints = store.query_one_required(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(status IN ('open', 'investigating')), 0) AS open_count"
        " FROM odour_complaints WHERE plant_code = ?"
        " AND date(received_at) BETWEEN ? AND ?",
        params,
    )
    runs = int(totals["runs"])
    exceeding = int(totals["exceeding"])
    return {
        "plant_code": plant["code"],
        "since": window[0],
        "until": window[1],
        "runs": runs,
        "exceeding_runs": exceeding,
        "exceedance_pct": round(100.0 * exceeding / runs, 1) if runs else None,
        "worst_predicted_ou_m3": _rounded(totals["worst_ou_m3"]),
        "mean_predicted_ou_m3": _rounded(totals["mean_ou_m3"]),
        "worst_odour_hours_pct": _rounded(totals["worst_hours_pct"]),
        "worst_h2s_ug_m3": _rounded(totals["worst_h2s"]),
        "by_source": [
            {**row, "exceeding": int(row["exceeding"]), "worst_ou_m3": _rounded(row["worst_ou_m3"])}
            for row in by_source
        ],
        "by_receptor": [
            {
                **row,
                "exceeding": int(row["exceeding"]),
                "worst_ou_m3": _rounded(row["worst_ou_m3"]),
                "worst_hours_pct": _rounded(row["worst_hours_pct"]),
            }
            for row in by_receptor
        ],
        "worst_source": by_source[0]["source_code"] if by_source else None,
        "worst_receptor": by_receptor[0]["receptor_code"] if by_receptor else None,
        "mitigations": int(mitigations["mitigations"]),
        "active_mitigations": int(mitigations["active"]),
        "planned_mitigations": int(mitigations["planned"]),
        "mitigation_cost_cents": int(mitigations["cost_cents"]),
        "mitigation_cost": specs.format_money(int(mitigations["cost_cents"])),
        "complaints": int(complaints["total"]),
        "open_complaints": int(complaints["open_count"]),
        "partial": runs == 0,
    }


def dispersion_trend(store: Store, plant_code: str) -> Row:
    """Monthly run outcomes for one plant, oldest first."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT substr(run_on, 1, 7) AS month, COUNT(*) AS runs,"
        " SUM(exceeds_threshold) AS exceeding, MAX(predicted_ou_m3) AS worst_ou_m3,"
        " AVG(odour_hours_pct) AS mean_hours_pct"
        " FROM odour_dispersion_runs WHERE plant_code = ?"
        " GROUP BY month ORDER BY month",
        (plant["code"],),
    )
    months = [
        {
            "month": row["month"],
            "runs": int(row["runs"]),
            "exceeding_runs": int(row["exceeding"]),
            "exceedance_pct": round(100.0 * int(row["exceeding"]) / int(row["runs"]), 1),
            "worst_predicted_ou_m3": _rounded(row["worst_ou_m3"]),
            "mean_odour_hours_pct": _rounded(row["mean_hours_pct"]),
        }
        for row in rows
    ]
    return {"plant_code": plant["code"], "months": months, "partial": not months}


def compare_dispersion(store: Store, since: str, until: str) -> Row:
    """Rank plants by modelled exceedance over a period."""
    window = specs.require_date_range(since, until)
    rows = store.query_all(
        "SELECT p.code AS plant_code, p.name AS plant_name,"
        " COUNT(r.code) AS runs, COALESCE(SUM(r.exceeds_threshold), 0) AS exceeding,"
        " MAX(r.predicted_ou_m3) AS worst_ou_m3, MAX(r.odour_hours_pct) AS worst_hours_pct"
        " FROM plants p LEFT JOIN odour_dispersion_runs r"
        " ON r.plant_code = p.code AND r.run_on BETWEEN ? AND ?"
        " GROUP BY p.code ORDER BY exceeding DESC, worst_ou_m3 DESC, p.code",
        window,
    )
    ranked = [
        {
            "plant_code": row["plant_code"],
            "plant_name": row["plant_name"],
            "runs": int(row["runs"]),
            "exceeding_runs": int(row["exceeding"]),
            "exceedance_pct": (
                round(100.0 * int(row["exceeding"]) / int(row["runs"]), 1) if row["runs"] else None
            ),
            "worst_predicted_ou_m3": _rounded(row["worst_ou_m3"]),
            "worst_odour_hours_pct": _rounded(row["worst_hours_pct"]),
        }
        for row in rows
    ]
    return {
        "since": window[0],
        "until": window[1],
        "plants": ranked,
        "partial": all(row["runs"] == 0 for row in ranked),
    }
