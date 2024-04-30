"""CSV dataset definitions for operational records.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these with the
process datasets into the closed export registry.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
OPERATIONS_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "flow": (
        ("plant_code", "reading_date", "flow_m3", "rainfall_mm"),
        "SELECT plant_code, reading_date, flow_m3, rainfall_mm FROM flow_readings"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR reading_date >= ?) AND (? IS NULL OR reading_date <= ?)"
        " ORDER BY plant_code, reading_date",
    ),
    "lab_results": (
        ("plant_code", "sample_code", "point", "sampled_at", "parameter", "value", "unit"),
        "SELECT s.plant_code, s.code AS sample_code, s.point, s.sampled_at,"
        " r.parameter, r.value, r.unit"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " AND (? IS NULL OR date(s.sampled_at) >= ?) AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY s.sampled_at, s.code, r.parameter",
    ),
    "sludge": (
        (
            "plant_code",
            "code",
            "produced_on",
            "wet_tonnes",
            "dry_solids_pct",
            "dry_tonnes",
            "status",
            "disposal_route",
            "disposed_on",
            "cost_cents",
        ),
        "SELECT plant_code, code, produced_on, wet_tonnes, dry_solids_pct,"
        " ROUND(wet_tonnes * dry_solids_pct / 100.0, 3) AS dry_tonnes,"
        " status, disposal_route, disposed_on, cost_cents FROM sludge_batches"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR produced_on >= ?) AND (? IS NULL OR produced_on <= ?)"
        " ORDER BY produced_on, code",
    ),
    "energy": (
        ("plant_code", "meter_code", "kind", "reading_date", "consumption", "unit", "cost_cents"),
        "SELECT m.plant_code, m.code AS meter_code, m.kind, r.reading_date,"
        " r.consumption, m.unit, r.cost_cents"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR r.reading_date >= ?) AND (? IS NULL OR r.reading_date <= ?)"
        " ORDER BY r.reading_date, m.code",
    ),
    "overflows": (
        (
            "plant_code",
            "catchment_code",
            "code",
            "started_at",
            "ended_at",
            "estimated_volume_m3",
            "cause",
            "status",
        ),
        "SELECT c.plant_code, o.catchment_code, o.code, o.started_at, o.ended_at,"
        " o.estimated_volume_m3, o.cause, o.status"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR date(o.started_at) >= ?) AND (? IS NULL OR date(o.started_at) <= ?)"
        " ORDER BY o.started_at, o.code",
    ),
}
