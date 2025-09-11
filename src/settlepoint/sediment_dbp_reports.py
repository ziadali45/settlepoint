"""Summary, trend, compare and watchlist for sediment and DBP.

The domain modules own campaigns, packages, locations and
results; this module only aggregates them. Every payload states
the thresholds it judged against and flags partial data instead
of presenting a thin sample as a clean bill of health.
"""

from __future__ import annotations

from typing import Any

from settlepoint import cleansing_packages, network, ranking, sediment_mgmt, specs
from settlepoint.store import Store

Row = dict[str, Any]


def sediment_summary(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Survey depth, cleansing verification and removal in a window."""
    start, end = specs.require_date_range(since, until)
    catchment = network.get_catchment(store, catchment_code)
    surveys = sediment_mgmt.list_surveys(store, None, str(catchment["code"]), start, end)
    packages = [
        p
        for p in cleansing_packages.list_packages(store, str(catchment["code"]))
        if start <= str(p["planned_on"]) <= end
    ]
    items = [item for package in packages for item in package["items"]]
    verified = [i for i in items if i["after_depth_mm"] is not None]
    return {
        "catchment_code": catchment["code"],
        "plant_code": catchment["plant_code"],
        "since": start,
        "until": end,
        "surveys": len(surveys),
        "pipes_surveyed": len({str(s["pipe_code"]) for s in surveys}),
        "mean_depth_pct": ranking.mean(ranking.field_values(surveys, "depth_pct_of_diameter"), 2),
        "heavy_surveys": sum(
            1 for s in surveys if float(s["depth_pct_of_diameter"]) >= sediment_mgmt.ACTION_BORE_PCT
        ),
        "action_bore_pct": sediment_mgmt.ACTION_BORE_PCT,
        "packages": len(packages),
        "package_items": len(items),
        "verified_items": len(verified),
        "passed_items": sum(1 for i in verified if i["verified_ok"]),
        "removed_kg": ranking.total(verified, "removed_kg"),
        "mean_reduction_pct": ranking.mean(ranking.optional_values(verified, "reduction_pct"), 2),
        "partial": not surveys,
    }


def sediment_trend(store: Store, catchment_code: str) -> Row:
    """Monthly survey count and mean bore loss for one catchment."""
    catchment = network.get_catchment(store, catchment_code)
    surveys = sediment_mgmt.list_surveys(store, None, str(catchment["code"]))
    months = []
    for month, rows in ranking.monthly_groups(surveys, "surveyed_on"):
        months.append(
            {
                "month": month,
                "surveys": len(rows),
                "mean_depth_pct": ranking.mean(
                    ranking.field_values(rows, "depth_pct_of_diameter"), 2
                ),
                "max_depth_pct": max(float(r["depth_pct_of_diameter"]) for r in rows),
                "heavy_surveys": sum(
                    1
                    for r in rows
                    if float(r["depth_pct_of_diameter"]) >= sediment_mgmt.ACTION_BORE_PCT
                ),
            }
        )
    return {
        "catchment_code": catchment["code"],
        "action_bore_pct": sediment_mgmt.ACTION_BORE_PCT,
        "months": months,
        "partial": not months,
    }


def sediment_compare(store: Store, since: str, until: str) -> Row:
    """Rank catchments by mean surveyed bore loss, lowest first."""
    start, end = specs.require_date_range(since, until)
    entries = []
    for catchment in network.list_catchments(store):
        summary = sediment_summary(store, str(catchment["code"]), start, end)
        entries.append(
            {
                "catchment_code": catchment["code"],
                "plant_code": catchment["plant_code"],
                "surveys": summary["surveys"],
                "mean_depth_pct": summary["mean_depth_pct"],
                "heavy_surveys": summary["heavy_surveys"],
                "removed_kg": summary["removed_kg"],
                "partial": summary["partial"],
            }
        )
    entries.sort(
        key=lambda e: (
            e["mean_depth_pct"] is None,
            float(e["mean_depth_pct"] or 0.0),
            str(e["catchment_code"]),
        )
    )
    best = entries[0]["catchment_code"] if entries and not entries[0]["partial"] else None
    return {
        "since": start,
        "until": end,
        "catchments": entries,
        "best_catchment": best,
        "partial": not entries or any(e["partial"] for e in entries),
    }


def sediment_watchlist(
    store: Store, catchment_code: str | None = None, as_of: str | None = None
) -> Row:
    """Pipes at watch score or action bore share, worst first."""
    reference = specs.as_of_day(as_of)
    if catchment_code:
        catchments = [network.get_catchment(store, catchment_code)]
    else:
        catchments = network.list_catchments(store)
    entries = []
    partial = not catchments
    for catchment in catchments:
        ranked = sediment_mgmt.prioritise(store, str(catchment["code"]), reference.isoformat())
        partial = partial or bool(ranked["partial"])
        for pipe in ranked["pipes"]:
            if (
                float(pipe["priority_score"]) >= sediment_mgmt.WATCH_SCORE
                or float(pipe["depth_pct_of_diameter"]) >= sediment_mgmt.ACTION_BORE_PCT
            ):
                entries.append({"catchment_code": catchment["code"], **pipe})
    entries.sort(key=lambda e: (-float(e["priority_score"]), str(e["pipe_code"])))
    return {
        "as_of": reference.isoformat(),
        "watch_score": sediment_mgmt.WATCH_SCORE,
        "action_bore_pct": sediment_mgmt.ACTION_BORE_PCT,
        "weights": sediment_mgmt.PRIORITY_WEIGHTS,
        "pipes": entries,
        "partial": partial,
    }
