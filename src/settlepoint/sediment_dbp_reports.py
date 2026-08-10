"""Summary, trend, compare and watchlist for sediment and DBP.

The domain modules own campaigns, packages, locations and
results; this module only aggregates them. Every payload states
the thresholds it judged against and flags partial data instead
of presenting a thin sample as a clean bill of health.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import (
    cleansing_packages,
    dbp,
    dbp_investigations,
    dbp_reports,
    network,
    plants,
    ranking,
    sediment_mgmt,
    sediment_surveys,
    specs,
)
from settlepoint.store import Store

Row = dict[str, Any]


def _ranked(
    entries: list[Row],
    metric: str,
    code_key: str,
    list_key: str,
    best_key: str,
    start: str,
    end: str,
    extra: Row | None = None,
) -> Row:
    """League table lowest-first; unmeasured entries last, partial flagged."""
    entries.sort(key=lambda e: (e[metric] is None, float(e[metric] or 0.0), str(e[code_key])))
    best = entries[0][code_key] if entries and not entries[0]["partial"] else None
    return {
        "since": start,
        "until": end,
        list_key: entries,
        best_key: best,
        **(extra or {}),
        "partial": not entries or any(e["partial"] for e in entries),
    }


def sediment_summary(store: Store, catchment_code: str, since: str, until: str) -> Row:
    """Survey depth, cleansing verification and removal in a window."""
    start, end = specs.require_date_range(since, until)
    catchment = network.get_catchment(store, catchment_code)
    surveys = sediment_surveys.list_surveys(store, None, str(catchment["code"]), start, end)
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
    surveys = sediment_surveys.list_surveys(store, None, str(catchment["code"]))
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
    return _ranked(
        entries, "mean_depth_pct", "catchment_code", "catchments", "best_catchment", start, end
    )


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


def dbp_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """DBP levels, exceedances and open investigations for a plant."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    results = dbp.list_results(store, None, str(plant["code"]), start, end)
    investigations = dbp_investigations.list_investigations(store, str(plant["code"]))
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "locations": len(dbp.list_locations(store, str(plant["code"]))),
        "results": len(results),
        "mean_tthm_ug_l": ranking.mean(ranking.field_values(results, "tthm_ug_l"), 3),
        "max_tthm_ug_l": max((float(r["tthm_ug_l"]) for r in results), default=None),
        "mean_haa5_ug_l": ranking.mean(ranking.field_values(results, "haa5_ug_l"), 3),
        "max_haa5_ug_l": max((float(r["haa5_ug_l"]) for r in results), default=None),
        "tthm_limit_ug_l": dbp.TTHM_LIMIT_UG_L,
        "haa5_limit_ug_l": dbp.HAA5_LIMIT_UG_L,
        "exceedance_results": sum(1 for r in results if not r["compliant"]),
        "open_investigations": sum(1 for i in investigations if i["status"] != "closed"),
        "partial": not results,
    }


def dbp_trend(store: Store, plant_code: str) -> Row:
    """Monthly mean and maximum THM/HAA for one plant."""
    plant = plants.get_plant(store, plant_code)
    results = dbp.list_results(store, None, str(plant["code"]))
    months = []
    for month, rows in ranking.monthly_groups(results, "sampled_on"):
        months.append(
            {
                "month": month,
                "results": len(rows),
                "mean_tthm_ug_l": ranking.mean(ranking.field_values(rows, "tthm_ug_l"), 3),
                "max_tthm_ug_l": max(float(r["tthm_ug_l"]) for r in rows),
                "mean_haa5_ug_l": ranking.mean(ranking.field_values(rows, "haa5_ug_l"), 3),
                "max_haa5_ug_l": max(float(r["haa5_ug_l"]) for r in rows),
                "exceedance_results": sum(1 for r in rows if not r["compliant"]),
            }
        )
    return {
        "plant_code": plant["code"],
        "tthm_limit_ug_l": dbp.TTHM_LIMIT_UG_L,
        "haa5_limit_ug_l": dbp.HAA5_LIMIT_UG_L,
        "months": months,
        "partial": not months,
    }


def dbp_compare(store: Store, since: str, until: str) -> Row:
    """Rank plants by mean total THM, lowest first."""
    start, end = specs.require_date_range(since, until)
    entries = []
    for plant in plants.list_plants(store):
        summary = dbp_summary(store, str(plant["code"]), start, end)
        entries.append(
            {
                "plant_code": plant["code"],
                "results": summary["results"],
                "mean_tthm_ug_l": summary["mean_tthm_ug_l"],
                "mean_haa5_ug_l": summary["mean_haa5_ug_l"],
                "exceedance_results": summary["exceedance_results"],
                "partial": summary["partial"],
            }
        )
    return _ranked(
        entries,
        "mean_tthm_ug_l",
        "plant_code",
        "plants",
        "best_plant",
        start,
        end,
        {"tthm_limit_ug_l": dbp.TTHM_LIMIT_UG_L, "haa5_limit_ug_l": dbp.HAA5_LIMIT_UG_L},
    )


def dbp_watchlist(store: Store, as_of: str | None = None) -> Row:
    """Locations near a limit, overdue a result, or under investigation.

    A location watches when either LRAA reaches the stated 80% of
    its limit, its latest result is older than its sampling
    interval (or missing), or an investigation is still open.
    """
    reference = specs.as_of_day(as_of)
    locations = dbp.list_locations(store, None, "active")
    entries = []
    partial = not locations
    for location in locations:
        average = dbp_reports.lraa(store, str(location["code"]), reference.isoformat())
        partial = partial or bool(average["partial"])
        reasons = []
        for key, label in (
            ("tthm_fraction_of_limit", "tthm_lraa_near_limit"),
            ("haa5_fraction_of_limit", "haa5_lraa_near_limit"),
        ):
            if average[key] is not None and float(average[key]) >= dbp.WATCH_FRACTION:
                reasons.append(label)
        latest = location["latest_sampled_on"]
        if latest is None:
            reasons.append("no_results")
        elif (
            specs.parse_date(str(latest), "sampled_on")
            + timedelta(days=int(location["interval_days"]))
            < reference
        ):
            reasons.append("result_overdue")
        open_cases = [
            i
            for i in dbp_investigations.list_investigations(store, str(location["plant_code"]))
            if i["location_code"] == location["code"] and i["status"] != "closed"
        ]
        if open_cases:
            reasons.append("open_investigation")
        if reasons:
            entries.append(
                {
                    "location_code": location["code"],
                    "plant_code": location["plant_code"],
                    "kind": location["kind"],
                    "latest_sampled_on": latest,
                    "interval_days": location["interval_days"],
                    "tthm_lraa_ug_l": average["tthm_lraa_ug_l"],
                    "haa5_lraa_ug_l": average["haa5_lraa_ug_l"],
                    "reasons": reasons,
                    "open_investigations": [i["code"] for i in open_cases],
                }
            )
    return {
        "as_of": reference.isoformat(),
        "watch_fraction_of_limit": dbp.WATCH_FRACTION,
        "tthm_limit_ug_l": dbp.TTHM_LIMIT_UG_L,
        "haa5_limit_ug_l": dbp.HAA5_LIMIT_UG_L,
        "locations": entries,
        "partial": partial,
    }
