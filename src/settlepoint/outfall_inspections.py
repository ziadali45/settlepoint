"""Diffuser port inspections at a registered outfall.

Port availability is inspected ports neither blocked nor damaged
as a percentage of ports inspected; coverage is inspected ports
as a percentage of all diffuser ports, and an inspection that did
not reach every port is partial, never scaled up. The outfall
register and its consent floors live in ``outfall``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, outfall, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
INSPECTION_METHODS = ("diver", "rov", "sonar", "cctv", "visual")
MAX_BLOCKAGE_WATCH_PCT = 50.0
INSPECTION_REGISTRY = entities.Registry(
    "diffuser_inspections", "diffuser inspection", "diffuser_inspection"
)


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


def create_inspection(
    store: Store,
    actor: str | None,
    code: str,
    outfall_code: str,
    inspection_inspected_on: str,
    inspection_method: str,
    inspection_inspector: str,
    inspection_ports_inspected: int,
    inspection_ports_blocked: int,
    *,
    inspection_ports_damaged: int = 0,
    inspection_max_blockage_pct: float = 0.0,
    inspection_finding: str = "",
) -> Row:
    """Record one diffuser inspection against a live outfall.

    Counts are measured, never scaled: an inspection that
    reached fewer ports than the diffuser has is partial, and
    claiming to have inspected more ports than exist, or more
    blocked and damaged ports than were inspected, is refused.
    """
    inspected = specs.require_whole(inspection_ports_inspected, "ports_inspected", 1, 1000)
    blocked = specs.require_non_negative_int(inspection_ports_blocked, "ports_blocked")
    damaged = specs.require_non_negative_int(inspection_ports_damaged, "ports_damaged")
    if blocked + damaged > inspected:
        raise invalid("ports_blocked", "blocked plus damaged must not exceed ports inspected")
    max_blockage = specs.require_non_negative(inspection_max_blockage_pct, "max_blockage_pct")
    if max_blockage > 100.0:
        raise invalid("max_blockage_pct", "must be at most 100")
    if blocked == 0 and max_blockage > 0:
        raise invalid("max_blockage_pct", "no blocked ports but a blockage was measured")
    values = {
        "inspected_on": specs.parse_date(inspection_inspected_on, "inspected_on").isoformat(),
        "method": specs.require_choice(inspection_method, INSPECTION_METHODS, "method"),
        "inspector": specs.require_text(inspection_inspector, "inspector"),
        "ports_inspected": inspected,
        "ports_blocked": blocked,
        "ports_damaged": damaged,
        "max_blockage_pct": max_blockage,
        "finding": specs.optional_text(inspection_finding, "finding"),
    }

    def _live(parent: Row) -> None:
        if parent["status"] == "decommissioned":
            raise conflict(f"outfall {parent['code']} is decommissioned")
        if inspected > int(parent["diffuser_ports"]):
            raise invalid(
                "ports_inspected",
                f"outfall {parent['code']} has only {parent['diffuser_ports']} diffuser ports",
            )

    return entities.create_child_entity(
        store,
        require_actor(actor),
        INSPECTION_REGISTRY,
        specs.require_code(code),
        outfall.get_outfall,
        outfall_code,
        "outfall_code",
        values,
        get_inspection,
        audit_prefix="outfall",
        check=_live,
    )
