"""Diffuser port inspections at a registered outfall.

Port availability is inspected ports neither blocked nor damaged
as a percentage of ports inspected; coverage is inspected ports
as a percentage of all diffuser ports, and an inspection that did
not reach every port is partial, never scaled up. The outfall
register and its consent floors live in ``outfall``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entity_readings, outfall, queries, specs
from settlepoint.store import Store

Row = dict[str, Any]
MAX_BLOCKAGE_WATCH_PCT = 50.0


def inspection_verdict(outfall: Row, inspection: Row) -> Row:
    """Availability, coverage and problems for one inspection."""
    inspected = int(inspection["ports_inspected"])
    unavailable = int(inspection["ports_blocked"]) + int(inspection["ports_damaged"])
    availability = round(100.0 * (inspected - unavailable) / inspected, 2)
    coverage = round(100.0 * inspected / int(outfall["diffuser_ports"]), 2)
    floor = float(outfall["min_port_availability_pct"])
    problems = []
    if availability < floor:
        problems.append("port_availability_below_consent")
    if float(inspection["max_blockage_pct"]) >= MAX_BLOCKAGE_WATCH_PCT:
        problems.append("severe_single_port_blockage")
    if int(inspection["ports_damaged"]) > 0:
        problems.append("damaged_ports")
    return {
        "available_ports": inspected - unavailable,
        "port_availability_pct": availability,
        "coverage_pct": coverage,
        "min_port_availability_pct": floor,
        "availability_margin_points": round(availability - floor, 2),
        "partial": coverage < 100.0,
        **entity_readings.verdict_fields(problems),
    }


_INSPECTION_SELECT = (
    "SELECT i.*, o.plant_code, o.diffuser_ports,"
    " o.min_port_availability_pct FROM diffuser_inspections i"
    " JOIN outfalls o ON o.code = i.outfall_code"
)


def _dress_inspection(inspection: Row) -> Row:
    return {**inspection, **inspection_verdict(inspection, inspection), "model": outfall.MODEL}


def get_inspection(store: Store, code: str) -> Row:
    inspection = queries.code_row(
        store, _INSPECTION_SELECT + " WHERE i.code = ?", "diffuser inspection", code
    )
    return _dress_inspection(inspection)


def list_inspections(
    store: Store,
    outfall_code: str | None = None,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    outfall_filter = specs.optional_code(outfall_code, "outfall")
    plant = specs.optional_code(plant_code, "plant")
    rows = queries.dated_rows(
        store,
        _INSPECTION_SELECT
        + " WHERE (? IS NULL OR i.outfall_code = ?) AND (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR i.inspected_on >= ?) AND (? IS NULL OR i.inspected_on <= ?)"
        " ORDER BY i.inspected_on, i.outfall_code, i.code",
        [outfall_filter, plant],
        since,
        until,
    )
    return [_dress_inspection(row) for row in rows]
