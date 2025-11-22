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
    "lab_sla": (
        (
            "plant_code",
            "code",
            "parameter",
            "priority",
            "received_at",
            "due_at",
            "reported_at",
            "status",
        ),
        "SELECT plant_code, code, parameter, priority, received_at, due_at,"
        " reported_at, status FROM lab_jobs"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR date(received_at) >= ?)"
        " AND (? IS NULL OR date(received_at) <= ?)"
        " ORDER BY received_at, code",
    ),
    "storm_events": (
        (
            "plant_code",
            "tank_code",
            "code",
            "kind",
            "started_at",
            "ended_at",
            "volume_m3",
            "rainfall_mm",
        ),
        "SELECT t.plant_code, e.tank_code, e.code, e.kind, e.started_at,"
        " e.ended_at, e.volume_m3, e.rainfall_mm FROM storm_tank_events e"
        " JOIN storm_tanks t ON t.code = e.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR date(e.started_at) >= ?)"
        " AND (? IS NULL OR date(e.started_at) <= ?)"
        " ORDER BY e.started_at, e.code",
    ),
    "flow_meter_checks": (
        (
            "plant_code",
            "meter_code",
            "code",
            "checked_on",
            "check_kind",
            "reference_m3h",
            "meter_m3h",
            "result",
        ),
        "SELECT m.plant_code, c.meter_code, c.code, c.checked_on, c.check_kind,"
        " c.reference_m3h, c.meter_m3h, c.result FROM flow_meter_checks c"
        " JOIN flow_meters m ON m.code = c.meter_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR c.checked_on >= ?) AND (? IS NULL OR c.checked_on <= ?)"
        " ORDER BY c.checked_on, c.code",
    ),
    "fog_services": (
        (
            "plant_code",
            "trap_code",
            "code",
            "serviced_on",
            "volume_removed_litres",
            "contractor",
            "disposal_route",
            "cost_cents",
        ),
        "SELECT t.plant_code, s.trap_code, s.code, s.serviced_on,"
        " s.volume_removed_litres, s.contractor, s.disposal_route, s.cost_cents"
        " FROM fog_services s JOIN grease_traps t ON t.code = s.trap_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR s.serviced_on >= ?) AND (? IS NULL OR s.serviced_on <= ?)"
        " ORDER BY s.serviced_on, s.code",
    ),
    "lining": (
        (
            "plant_code",
            "project_code",
            "code",
            "pipe_code",
            "method",
            "length_m",
            "installed_on",
            "status",
        ),
        "SELECT p.plant_code, r.project_code, r.code, r.pipe_code, r.method,"
        " r.length_m, r.installed_on, r.status FROM lining_runs r"
        " JOIN lining_projects p ON p.code = r.project_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR r.installed_on >= ?)"
        " AND (? IS NULL OR r.installed_on <= ?)"
        " ORDER BY r.installed_on, r.code",
    ),
    "permit_forecast_snapshots": (
        (
            "plant_code",
            "code",
            "permit_code",
            "parameter",
            "averaging",
            "as_of",
            "limit_value",
            "projected_value",
            "headroom_pct",
            "breach_date",
            "risk_band",
            "load_reduction_pct",
        ),
        "SELECT p.plant_code, s.code, s.permit_code, s.parameter, s.averaging,"
        " s.as_of, s.limit_value, s.projected_value, s.headroom_pct,"
        " s.breach_date, s.risk_band, s.load_reduction_pct"
        " FROM permit_forecast_snapshots s JOIN permits p ON p.code = s.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR s.as_of >= ?) AND (? IS NULL OR s.as_of <= ?)"
        " ORDER BY s.as_of, s.code",
    ),
    "dispatch": (
        (
            "plant_code",
            "plan_on",
            "plan_code",
            "unit_code",
            "hour",
            "load_kw",
            "electricity_kwh",
            "heat_kwh",
            "gas_m3",
        ),
        "SELECT p.plant_code, p.plan_on, s.plan_code, s.unit_code, s.hour,"
        " s.load_kw, s.electricity_kwh, s.heat_kwh, s.gas_m3"
        " FROM dispatch_slots s JOIN dispatch_plans p ON p.code = s.plan_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR p.plan_on >= ?) AND (? IS NULL OR p.plan_on <= ?)"
        " ORDER BY p.plan_on, s.hour, s.unit_code",
    ),
}
