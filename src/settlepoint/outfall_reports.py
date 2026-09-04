"""Compliance, summary, trend, due and watchlist for outfalls.

Every verdict comes from the inspection and plume rules in
``outfall_inspections`` and ``outfall_plume``; this module only
aggregates them and restates the consent basis. Thin data is flagged
partial: an outfall with no inspection or no plume observation
is never presented as compliant, and a partial-coverage
inspection cannot clear the availability floor on its own.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import (
    entity_shapes,
    outfall,
    outfall_campaigns,
    outfall_inspections,
    outfall_plume,
    outfall_tide,
    plants,
    ranking,
    specs,
)
from settlepoint.store import Store

Row = dict[str, Any]


def _constants() -> Row:
    return {
        "model": outfall.MODEL,
        "max_blockage_watch_pct": outfall_inspections.MAX_BLOCKAGE_WATCH_PCT,
        "availability_watch_points": outfall.AVAILABILITY_WATCH_POINTS,
        "dilution_watch_ratio": outfall_plume.DILUTION_WATCH_RATIO,
    }


def outfall_compliance(store: Store, code: str, as_of: str | None = None) -> Row:
    """Latest inspection and plume verdicts against the consent."""
    reference = specs.as_of_day(as_of)
    parent = outfall.get_outfall(store, code)
    inspections = [
        row
        for row in outfall_inspections.list_inspections(store, str(parent["code"]))
        if str(row["inspected_on"]) <= reference.isoformat()
    ]
    plumes = [
        row
        for row in outfall_plume.list_observations(store, str(parent["code"]))
        if str(row["observed_on"]) <= reference.isoformat()
    ]
    latest_inspection = inspections[-1] if inspections else None
    latest_plume = plumes[-1] if plumes else None
    problems = []
    if latest_inspection is None:
        problems.append("never_inspected")
    elif latest_inspection["partial"]:
        problems.append("latest_inspection_partial_coverage")
    elif not latest_inspection["compliant"]:
        problems.extend(latest_inspection["problems"])
    if latest_plume is None:
        problems.append("no_plume_observation")
    elif not latest_plume["compliant"]:
        problems.extend(latest_plume["problems"])
    return {
        "outfall_code": parent["code"],
        "plant_code": parent["plant_code"],
        "receiving_water": parent["receiving_water"],
        "consent_ref": parent["consent_ref"],
        "status": parent["status"],
        "as_of": reference.isoformat(),
        "min_dilution_factor": float(parent["min_dilution_factor"]),
        "min_port_availability_pct": float(parent["min_port_availability_pct"]),
        "inspections": len(inspections),
        "latest_inspection_code": latest_inspection["code"] if latest_inspection else None,
        "latest_inspected_on": latest_inspection["inspected_on"] if latest_inspection else None,
        "latest_port_availability_pct": (
            latest_inspection["port_availability_pct"] if latest_inspection else None
        ),
        "latest_coverage_pct": latest_inspection["coverage_pct"] if latest_inspection else None,
        "plume_observations": len(plumes),
        "latest_plume_code": latest_plume["code"] if latest_plume else None,
        "latest_plume_on": latest_plume["observed_on"] if latest_plume else None,
        "latest_measured_dilution": (latest_plume["measured_dilution"] if latest_plume else None),
        "latest_dilution_ratio_to_consent": (
            latest_plume["dilution_ratio_to_consent"] if latest_plume else None
        ),
        "dilution_breaches": sum(1 for row in plumes if not row["compliant"]),
        "problems": problems,
        "compliant": not problems,
        **_constants(),
        "partial": latest_inspection is None or latest_plume is None,
    }


def outfall_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Inspections, dilution and tide windows for one plant."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    code = str(plant["code"])
    inspections = outfall_inspections.list_inspections(store, None, code, start, end)
    plumes = outfall_plume.list_observations(store, None, code, None, start, end)
    windows = [
        row
        for row in outfall_tide.list_windows(store, None, code)
        if start <= str(row["opens_at"])[:10] <= end
    ]
    complete = [row for row in windows if row["status"] == "complete"]
    availability = ranking.field_values(inspections, "port_availability_pct")
    ratios = ranking.field_values(plumes, "dilution_ratio_to_consent")
    return {
        "plant_code": code,
        "since": start,
        "until": end,
        "outfalls": len(outfall.list_outfalls(store, code)),
        "inspections": len(inspections),
        "mean_port_availability_pct": ranking.mean(availability, 2),
        "min_port_availability_pct": round(min(availability), 2) if availability else None,
        "inspections_below_consent": sum(
            1 for row in inspections if "port_availability_below_consent" in row["problems"]
        ),
        "partial_inspections": sum(1 for row in inspections if row["partial"]),
        "plume_observations": len(plumes),
        "mean_dilution_ratio": ranking.mean(ratios, 4),
        "min_dilution_ratio": round(min(ratios), 4) if ratios else None,
        "dilution_breaches": sum(1 for row in plumes if not row["compliant"]),
        "tide_windows": len(windows),
        "tide_windows_complete": len(complete),
        "tide_windows_missed": sum(1 for row in windows if row["status"] == "missed"),
        "mean_tide_utilisation_pct": ranking.optional_mean(complete, "utilisation_pct", 2),
        "open_campaigns": sum(
            1
            for row in outfall_campaigns.list_campaigns(store, None, code)
            if row["status"] in ("planned", "active")
        ),
        **_constants(),
        "partial": not inspections or not plumes,
    }


def outfall_trend(store: Store, plant_code: str) -> Row:
    """Monthly inspection availability and dilution for a plant."""
    plant = plants.get_plant(store, plant_code)
    code = str(plant["code"])
    inspections = outfall_inspections.list_inspections(store, None, code)
    plumes = outfall_plume.list_observations(store, None, code)
    months = []
    keys = sorted(
        {str(row["inspected_on"])[:7] for row in inspections}
        | {str(row["observed_on"])[:7] for row in plumes}
    )
    for month in keys:
        month_inspections = [r for r in inspections if str(r["inspected_on"])[:7] == month]
        month_plumes = [r for r in plumes if str(r["observed_on"])[:7] == month]
        months.append(
            {
                "month": month,
                "inspections": len(month_inspections),
                "mean_port_availability_pct": ranking.mean(
                    ranking.field_values(month_inspections, "port_availability_pct"), 2
                ),
                "plume_observations": len(month_plumes),
                "mean_dilution_ratio": ranking.mean(
                    ranking.field_values(month_plumes, "dilution_ratio_to_consent"), 4
                ),
                "dilution_breaches": sum(1 for r in month_plumes if not r["compliant"]),
            }
        )
    return {"plant_code": code, "months": months, **_constants(), "partial": not months}


def outfall_compare(store: Store, since: str, until: str) -> Row:
    """Rank plants by mean dilution ratio to consent, best first."""
    result = ranking.compare_plants(
        store, since, until, outfall_summary, "mean_dilution_ratio", "best_plant"
    )
    return {**result, **_constants()}


def _next_inspection_due(parent: Row) -> str | None:
    if parent["latest_inspected_on"] is None:
        return None
    inspected = specs.parse_date(str(parent["latest_inspected_on"]), "inspected_on")
    return (inspected + timedelta(days=int(parent["inspection_interval_days"]))).isoformat()


def due_inspections(
    store: Store, plant_code: str | None = None, as_of: str | None = None, within_days: int = 30
) -> Row:
    """Live outfalls overdue or due soon for a diffuser inspection."""
    plant = specs.optional_code(plant_code, "plant")
    states = [
        {**row, "next_inspection_due_on": _next_inspection_due(row)}
        for row in outfall.list_outfalls(store, plant)
    ]
    result = entity_shapes.due_list(
        states,
        skip_status="decommissioned",
        due_key="next_inspection_due_on",
        never_state="never_inspected",
        as_of=as_of,
        within_days=within_days,
    )
    return {**result, "plant_code": plant, **_constants()}


def outfall_watchlist(store: Store, as_of: str | None = None) -> Row:
    """Outfalls near a consent floor, overdue or unmeasured.

    An outfall watches when its latest availability is below
    the consent floor or within the stated watch points of it,
    its latest dilution is below consent or inside the watch
    ratio, its inspection is overdue or never happened, or its
    latest inspection reached only part of the diffuser.
    """
    reference = specs.as_of_day(as_of)
    entries = []
    live = [row for row in outfall.list_outfalls(store) if row["status"] != "decommissioned"]
    for parent in live:
        verdict = outfall_compliance(store, str(parent["code"]), reference.isoformat())
        reasons = []
        availability = verdict["latest_port_availability_pct"]
        if availability is not None:
            floor = float(parent["min_port_availability_pct"])
            if float(availability) < floor:
                reasons.append("port_availability_below_consent")
            elif float(availability) < floor + outfall.AVAILABILITY_WATCH_POINTS:
                reasons.append("port_availability_near_consent_floor")
        ratio = verdict["latest_dilution_ratio_to_consent"]
        if ratio is not None and float(ratio) < 1.0:
            reasons.append("dilution_below_consent")
        elif ratio is not None and float(ratio) < outfall_plume.DILUTION_WATCH_RATIO:
            reasons.append("dilution_near_consent_floor")
        if "latest_inspection_partial_coverage" in verdict["problems"]:
            reasons.append("latest_inspection_partial_coverage")
        due_on = _next_inspection_due(parent)
        if due_on is None:
            reasons.append("never_inspected")
        elif due_on < reference.isoformat():
            reasons.append("inspection_overdue")
        if verdict["latest_plume_code"] is None:
            reasons.append("no_plume_observation")
        if reasons:
            entries.append(
                {
                    "outfall_code": parent["code"],
                    "plant_code": parent["plant_code"],
                    "receiving_water": parent["receiving_water"],
                    "consent_ref": parent["consent_ref"],
                    "latest_port_availability_pct": availability,
                    "latest_dilution_ratio_to_consent": ratio,
                    "next_inspection_due_on": due_on,
                    "compliant": verdict["compliant"],
                    "reasons": reasons,
                }
            )
    entries.sort(
        key=lambda e: (float(e["latest_dilution_ratio_to_consent"] or 0.0), str(e["outfall_code"]))
    )
    return {
        "as_of": reference.isoformat(),
        "outfalls": entries,
        **_constants(),
        "partial": not live,
    }
