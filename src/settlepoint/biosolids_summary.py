"""Biosolids QA summaries, trend, route cohorts and plant ranking.

Pass rates count samples, not batches, because a retest is a new
measurement of the same material and hiding it would flatter the
works. The worst-parameter frequency table is the operational
point of the summary: it names the metal or pathogen that keeps
holding batches, per plant, month or disposal-route cohort.
"""

from __future__ import annotations

from typing import Any

from settlepoint import biosolids_reports, plants, ranking, specs
from settlepoint.store import Store

Row = dict[str, Any]
_METALS = (
    "cadmium_mg_kg_ds",
    "lead_mg_kg_ds",
    "zinc_mg_kg_ds",
    "copper_mg_kg_ds",
    "nickel_mg_kg_ds",
    "mercury_mg_kg_ds",
)


def _verdict_counts(rows: list[Row]) -> dict[str, int]:
    return {
        verdict: sum(1 for row in rows if row["verdict"] == verdict)
        for verdict in biosolids_reports.VERDICTS
    }


def _worst_frequency(rows: list[Row]) -> list[Row]:
    counts: dict[str, int] = {}
    for row in rows:
        if row["verdict"] != "pass":
            counts[str(row["worst_parameter"])] = counts.get(str(row["worst_parameter"]), 0) + 1
    return [
        {"parameter": parameter, "samples": count}
        for parameter, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _aggregate(rows: list[Row]) -> Row:
    counts = _verdict_counts(rows)
    return {
        "samples": len(rows),
        "batches_sampled": len({row["batch_code"] for row in rows}),
        "verdict_counts": counts,
        "pass_rate_pct": ranking.pct(counts["pass"], len(rows)),
        "retests": sum(1 for row in rows if row["sample_kind"] == "retest"),
        "mean_dry_solids_pct": ranking.mean(ranking.field_values(rows, "dry_solids_pct"), 2),
        "mean_nitrogen_pct_ds": ranking.mean(ranking.field_values(rows, "nitrogen_pct_ds"), 3),
        "mean_phosphorus_pct_ds": ranking.mean(ranking.field_values(rows, "phosphorus_pct_ds"), 3),
        "metal_maxima_mg_kg_ds": {
            metal: max((float(row[metal]) for row in rows), default=None) for metal in _METALS
        },
        "worst_parameter_frequency": _worst_frequency(rows),
    }


def qa_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> Row:
    """QA verdicts and decision outcomes for one plant and period."""
    plant = plants.get_plant(store, plant_code)
    rows = biosolids_reports.list_samples(store, str(plant["code"]), None, None, None, since, until)
    decisions = store.query_all(
        "SELECT d.decision FROM biosolids_batch_decisions d"
        " JOIN sludge_batches b ON b.code = d.batch_code"
        " WHERE b.plant_code = ?"
        " AND (? IS NULL OR d.decided_on >= ?) AND (? IS NULL OR d.decided_on <= ?)",
        (plant["code"], *specs.optional_date_range(since, until)),
    )
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        **_aggregate(rows),
        "decision_counts": {
            decision: sum(1 for row in decisions if row["decision"] == decision)
            for decision in biosolids_reports.DECISIONS
        },
        "partial": not rows,
    }


def qa_trend(store: Store, plant_code: str) -> Row:
    """Monthly QA verdicts and pass rate for one plant."""
    plant = plants.get_plant(store, plant_code)
    rows = biosolids_reports.list_samples(store, str(plant["code"]))
    entries = [
        {"month": month, **_aggregate(month_rows)}
        for month, month_rows in ranking.monthly_groups(rows, "sampled_on")
    ]
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def route_cohorts(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> Row:
    """QA outcomes grouped by intended disposal route."""
    plant = specs.optional_code(plant_code, "plant")
    if plant is not None:
        plants.get_plant(store, plant)
    rows = biosolids_reports.list_samples(store, plant, None, None, None, since, until)
    cohorts = []
    for route in specs.DISPOSAL_ROUTES:
        cohort_rows = [row for row in rows if row["route"] == route]
        if cohort_rows:
            cohorts.append({"route": route, **_aggregate(cohort_rows)})
    cohorts.sort(key=lambda cohort: (cohort["pass_rate_pct"] is None, cohort["pass_rate_pct"]))
    return {
        "plant_code": plant,
        "since": since,
        "until": until,
        "cohorts": cohorts,
        "weakest_route": cohorts[0]["route"] if cohorts else None,
        "partial": not cohorts,
    }


def compare_qa_plants(store: Store, since: str, until: str) -> Row:
    """Rank plants by QA pass rate over a shared period."""
    return ranking.compare_plants(
        store, since, until, qa_summary, "pass_rate_pct", "best_pass_rate_plant"
    )
