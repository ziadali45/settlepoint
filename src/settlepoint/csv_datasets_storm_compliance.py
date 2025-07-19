"""CSV dataset definitions for storm overflow compliance returns.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Snapshots export as frozen, so a regulator
spreadsheet matches the submitted return exactly.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
STORM_COMPLIANCE_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "storm_return_snapshots": (
        (
            "plant_code",
            "period_code",
            "kind",
            "period_start",
            "period_end",
            "status",
            "catchment_code",
            "target_code",
            "spills",
            "dry_spills",
            "open_spills",
            "missing_duration",
            "total_duration_hours",
            "longest_duration_hours",
            "volume_m3",
            "rainfall_mm",
            "monitor_days",
            "expected_days",
            "completeness_pct",
            "classification",
        ),
        "SELECT p.plant_code, s.period_code, p.kind, p.period_start,"
        " p.period_end, p.status, s.catchment_code, s.target_code,"
        " s.spills, s.dry_spills, s.open_spills, s.missing_duration,"
        " s.total_duration_hours, s.longest_duration_hours, s.volume_m3,"
        " s.rainfall_mm, s.monitor_days, s.expected_days,"
        " s.completeness_pct, s.classification"
        " FROM storm_return_snapshots s"
        " JOIN storm_return_periods p ON p.code = s.period_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR p.period_start >= ?)"
        " AND (? IS NULL OR p.period_end <= ?)"
        " ORDER BY p.period_start, s.period_code, s.catchment_code",
    ),
    "storm_monitor_days": (
        (
            "plant_code",
            "catchment_code",
            "read_on",
            "rainfall_mm",
            "monitor_uptime_pct",
            "gauge_status",
        ),
        "SELECT c.plant_code, m.catchment_code, m.read_on, m.rainfall_mm,"
        " m.monitor_uptime_pct, m.gauge_status"
        " FROM storm_monitor_days m JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR m.read_on >= ?) AND (? IS NULL OR m.read_on <= ?)"
        " ORDER BY m.read_on, m.catchment_code",
    ),
    "storm_investigations": (
        (
            "plant_code",
            "catchment_code",
            "code",
            "overflow_code",
            "opened_on",
            "due_on",
            "status",
            "root_cause",
            "owner",
            "closed_on",
        ),
        "SELECT c.plant_code, o.catchment_code, i.code, i.overflow_code,"
        " i.opened_on, i.due_on, i.status, i.root_cause, i.owner, i.closed_on"
        " FROM storm_investigations i"
        " JOIN overflow_events o ON o.code = i.overflow_code"
        " JOIN catchments c ON c.code = o.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR i.opened_on >= ?) AND (? IS NULL OR i.opened_on <= ?)"
        " ORDER BY i.opened_on, i.code",
    ),
}
