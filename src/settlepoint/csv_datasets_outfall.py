"""CSV dataset definitions for outfall and diffuser management.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Outfall rows reach their plant through
the outfall that owns them.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
OUTFALL_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "diffuser_inspections": (
        (
            "plant_code",
            "outfall_code",
            "code",
            "inspected_on",
            "method",
            "inspector",
            "ports_inspected",
            "ports_blocked",
            "ports_damaged",
            "max_blockage_pct",
        ),
        "SELECT o.plant_code, i.outfall_code, i.code, i.inspected_on,"
        " i.method, i.inspector, i.ports_inspected, i.ports_blocked,"
        " i.ports_damaged, i.max_blockage_pct"
        " FROM diffuser_inspections i"
        " JOIN outfalls o ON o.code = i.outfall_code"
        " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR i.inspected_on >= ?) AND (? IS NULL OR i.inspected_on <= ?)"
        " ORDER BY i.inspected_on, i.outfall_code, i.code",
    ),
    "plume_observations": (
        (
            "plant_code",
            "outfall_code",
            "code",
            "observed_on",
            "tide_state",
            "method",
            "effluent_flow_m3d",
            "current_speed_m_s",
            "measured_dilution",
            "mixing_zone_distance_m",
        ),
        "SELECT o.plant_code, p.outfall_code, p.code, p.observed_on,"
        " p.tide_state, p.method, p.effluent_flow_m3d,"
        " p.current_speed_m_s, p.measured_dilution, p.mixing_zone_distance_m"
        " FROM plume_observations p"
        " JOIN outfalls o ON o.code = p.outfall_code"
        " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR p.observed_on >= ?) AND (? IS NULL OR p.observed_on <= ?)"
        " ORDER BY p.observed_on, p.outfall_code, p.code",
    ),
    "tide_discharge_windows": (
        (
            "plant_code",
            "outfall_code",
            "code",
            "opens_at",
            "closes_at",
            "tide_state",
            "tide_height_m",
            "planned_volume_m3",
            "actual_volume_m3",
            "status",
        ),
        "SELECT o.plant_code, w.outfall_code, w.code, w.opens_at,"
        " w.closes_at, w.tide_state, w.tide_height_m,"
        " w.planned_volume_m3, w.actual_volume_m3, w.status"
        " FROM tide_discharge_windows w"
        " JOIN outfalls o ON o.code = w.outfall_code"
        " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR substr(w.opens_at, 1, 10) >= ?)"
        " AND (? IS NULL OR substr(w.opens_at, 1, 10) <= ?)"
        " ORDER BY w.opens_at, w.code",
    ),
}
