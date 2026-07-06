"""Outfall register and diffuser port inspections.

Each outfall discharges to a stated receiving water through a
diffuser of stated ports, diameter and depth. Its consent
reference carries two floors: a minimum initial dilution
factor at the mixing-zone edge and a minimum percentage of
diffuser ports available, plus an inspection interval.

Stated model, repeated in every verdict payload: port
availability is inspected ports neither blocked nor damaged
as a percentage of ports inspected; coverage is inspected
ports as a percentage of all diffuser ports, and an inspection
that did not reach every port is partial, never scaled up. A
plume observation (``outfall_plume``) is compliant when its
measured dilution reaches the consent minimum.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, entity_shapes, queries, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
WATER_KINDS = ("sea", "estuary", "river", "lake")
OUTFALL_STATUSES = ("active", "standby", "decommissioned")
OUTFALL_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("standby", "decommissioned"),
    "standby": ("active", "decommissioned"),
    "decommissioned": (),
}
INSPECTION_METHODS = ("diver", "rov", "sonar", "cctv", "visual")
MAX_BLOCKAGE_WATCH_PCT = 50.0
AVAILABILITY_WATCH_POINTS = 5.0
MODEL = (
    "port availability = inspected ports neither blocked nor damaged /"
    " ports inspected; coverage = ports inspected / diffuser ports;"
    " partial below full coverage; plume compliant at consent dilution"
)
OUTFALL_REGISTRY = entities.Registry("outfalls", "outfall", "outfall")
INSPECTION_REGISTRY = entities.Registry(
    "diffuser_inspections", "diffuser inspection", "diffuser_inspection"
)


def create_outfall(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    outfall_name: str,
    outfall_receiving_water: str,
    outfall_water_kind: str,
    outfall_consent_ref: str,
    outfall_diffuser_ports: int,
    outfall_port_diameter_mm: float,
    outfall_depth_m: float,
    outfall_min_dilution_factor: float,
    *,
    outfall_offshore_length_m: float = 0.0,
    outfall_min_port_availability_pct: float = 80.0,
    outfall_inspection_interval_days: int = 365,
) -> Row:
    """Register one outfall at a plant, active immediately."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        OUTFALL_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(outfall_name, "name"),
            "receiving_water": specs.require_text(outfall_receiving_water, "receiving_water"),
            "water_kind": specs.require_choice(outfall_water_kind, WATER_KINDS, "water_kind"),
            "consent_ref": specs.require_text(outfall_consent_ref, "consent_ref"),
            "diffuser_ports": specs.require_whole(
                outfall_diffuser_ports, "diffuser_ports", 1, 1000
            ),
            "port_diameter_mm": specs.require_positive(
                outfall_port_diameter_mm, "port_diameter_mm"
            ),
            "depth_m": specs.require_positive(outfall_depth_m, "depth_m"),
            "offshore_length_m": specs.require_non_negative(
                outfall_offshore_length_m, "offshore_length_m"
            ),
            "min_dilution_factor": specs.require_positive(
                outfall_min_dilution_factor, "min_dilution_factor"
            ),
            "min_port_availability_pct": specs.require_positive_at_most(
                outfall_min_port_availability_pct, "min_port_availability_pct", 100.0
            ),
            "inspection_interval_days": specs.require_whole(
                outfall_inspection_interval_days, "inspection_interval_days", 1, 3650
            ),
            "status": "active",
        },
        get_outfall,
    )


_LATEST = (
    entity_shapes.LatestSpec(
        "inspection", "diffuser_inspections", "outfall_code", ("inspected_on", "code")
    ),
    entity_shapes.LatestSpec(
        "plume", "plume_observations", "outfall_code", ("observed_on", "code")
    ),
)


def _dress_outfall(outfall: Row, latest: entity_shapes.Latest) -> Row:
    inspection = latest["inspection"]
    plume = latest["plume"]
    return {
        **outfall,
        "latest_inspection_code": inspection["code"] if inspection else None,
        "latest_inspected_on": inspection["inspected_on"] if inspection else None,
        "latest_plume_code": plume["code"] if plume else None,
        "latest_plume_on": plume["observed_on"] if plume else None,
        "latest_measured_dilution": plume["measured_dilution"] if plume else None,
    }


def _counts(store: Store, table: str) -> dict[str, int]:
    rows = store.query_all(
        f"SELECT outfall_code, COUNT(*) AS rows FROM {table} GROUP BY outfall_code"
    )
    return {str(row["outfall_code"]): int(row["rows"]) for row in rows}


def get_outfall(store: Store, code: str) -> Row:
    outfall = store.fetch_code("outfalls", "outfall", code)
    dressed = entity_shapes.dress_entity(store, outfall, _LATEST, _dress_outfall)
    return {
        **dressed,
        "inspections": _counts(store, "diffuser_inspections").get(str(outfall["code"]), 0),
        "plume_observations": _counts(store, "plume_observations").get(str(outfall["code"]), 0),
    }


def list_outfalls(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    outfalls = entity_shapes.list_plant_entities(
        store, "outfalls", OUTFALL_STATUSES, _dress_outfall, _LATEST, plant_code, status
    )
    inspections = _counts(store, "diffuser_inspections")
    plumes = _counts(store, "plume_observations")
    return [
        {
            **row,
            "inspections": inspections.get(str(row["code"]), 0),
            "plume_observations": plumes.get(str(row["code"]), 0),
        }
        for row in outfalls
    ]


set_outfall_status = entities.status_setter(
    OUTFALL_REGISTRY, OUTFALL_TRANSITIONS, OUTFALL_STATUSES, get_outfall
)


def set_outfall_consent(
    store: Store,
    actor: str | None,
    code: str,
    outfall_consent_ref: str,
    outfall_min_dilution_factor: float,
    outfall_min_port_availability_pct: float,
) -> Row:
    """Restate an outfall's consent reference and its two floors."""
    actor = require_actor(actor)
    consent_ref = specs.require_text(outfall_consent_ref, "consent_ref")
    dilution = specs.require_positive(outfall_min_dilution_factor, "min_dilution_factor")
    availability = specs.require_positive_at_most(
        outfall_min_port_availability_pct, "min_port_availability_pct", 100.0
    )
    with store.transaction():
        outfall = get_outfall(store, code)
        if outfall["status"] == "decommissioned":
            raise conflict(f"outfall {outfall['code']} is decommissioned")
        store.execute(
            "UPDATE outfalls SET consent_ref = ?, min_dilution_factor = ?,"
            " min_port_availability_pct = ? WHERE code = ?",
            (consent_ref, dilution, availability, outfall["code"]),
        )
        store.audit(
            actor,
            "consent",
            "outfall",
            str(outfall["code"]),
            f"{consent_ref} dilution>={dilution:g} availability>={availability:g}%",
        )
    return get_outfall(store, str(outfall["code"]))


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
    return {**inspection, **inspection_verdict(inspection, inspection), "model": MODEL}


def get_inspection(store: Store, code: str) -> Row:
    inspection = queries.code_row(
        store, _INSPECTION_SELECT + " WHERE i.code = ?", "diffuser inspection", code
    )
    return _dress_inspection(inspection)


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

    def _live(outfall: Row) -> None:
        if outfall["status"] == "decommissioned":
            raise conflict(f"outfall {outfall['code']} is decommissioned")
        if inspected > int(outfall["diffuser_ports"]):
            raise invalid(
                "ports_inspected",
                f"outfall {outfall['code']} has only {outfall['diffuser_ports']} diffuser ports",
            )

    return entities.create_child_entity(
        store,
        require_actor(actor),
        INSPECTION_REGISTRY,
        specs.require_code(code),
        get_outfall,
        outfall_code,
        "outfall_code",
        values,
        get_inspection,
        audit_prefix="outfall",
        check=_live,
    )


def list_inspections(
    store: Store,
    outfall_code: str | None = None,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    outfall = specs.optional_code(outfall_code, "outfall")
    plant = specs.optional_code(plant_code, "plant")
    rows = queries.dated_rows(
        store,
        _INSPECTION_SELECT
        + " WHERE (? IS NULL OR i.outfall_code = ?) AND (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR i.inspected_on >= ?) AND (? IS NULL OR i.inspected_on <= ?)"
        " ORDER BY i.inspected_on, i.outfall_code, i.code",
        [outfall, plant],
        since,
        until,
    )
    return [_dress_inspection(row) for row in rows]
