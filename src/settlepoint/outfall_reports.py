"""Compliance, summary, trend, due and watchlist for outfalls.

Every verdict comes from the inspection and plume rules in
``outfall`` and ``outfall_plume``; this module only aggregates
them and restates the consent basis. Thin data is flagged
partial: an outfall with no inspection or no plume observation
is never presented as compliant, and a partial-coverage
inspection cannot clear the availability floor on its own.
"""

from __future__ import annotations

from typing import Any

from settlepoint import (
    outfall,
    outfall_campaigns,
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
        "max_blockage_watch_pct": outfall.MAX_BLOCKAGE_WATCH_PCT,
        "availability_watch_points": outfall.AVAILABILITY_WATCH_POINTS,
        "dilution_watch_ratio": outfall_plume.DILUTION_WATCH_RATIO,
    }


def outfall_compliance(store: Store, code: str, as_of: str | None = None) -> Row:
    """Latest inspection and plume verdicts against the consent."""
    reference = specs.as_of_day(as_of)
    parent = outfall.get_outfall(store, code)
    inspections = [
        row
        for row in outfall.list_inspections(store, str(parent["code"]))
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
    inspections = outfall.list_inspections(store, None, code, start, end)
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
