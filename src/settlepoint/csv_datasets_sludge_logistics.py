"""CSV dataset definitions for sludge storage and logistics runs.

Each dataset is a fixed, literal query with bound plant/since/until
filter parameters; ``csv_export`` merges these into the closed
export registry.
"""

from __future__ import annotations

LOGISTICS_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "sludge_storage_levels": (
        (
            "plant_code",
            "storage_code",
            "code",
            "read_on",
            "level_wet_tonnes",
            "capacity_wet_tonnes",
            "source",
        ),
        "SELECT u.plant_code, l.storage_code, l.code, l.read_on,"
        " l.level_wet_tonnes, u.capacity_wet_tonnes, l.source"
        " FROM sludge_storage_levels l"
        " JOIN sludge_storage_units u ON u.code = l.storage_code"
        " WHERE (? IS NULL OR u.plant_code = ?)"
        " AND (? IS NULL OR l.read_on >= ?) AND (? IS NULL OR l.read_on <= ?)"
        " ORDER BY l.read_on, l.storage_code, l.code",
    ),
    "sludge_logistics_assignments": (
        (
            "plant_code",
            "run_code",
            "week_start",
            "objective",
            "code",
            "batch_code",
            "outlet_code",
            "vehicle_code",
            "load_code",
            "scheduled_on",
            "wet_tonnes",
            "dry_tonnes",
            "gate_cents",
            "haul_cents",
            "vehicle_cents",
            "cost_cents",
            "co2_kg",
            "status",
            "reasons",
            "actual_wet_tonnes",
            "actual_cost_cents",
            "delivered_on",
        ),
        "SELECT b.plant_code, a.run_code, r.week_start, r.objective, a.code,"
        " a.batch_code, a.outlet_code, a.vehicle_code, a.load_code,"
        " a.scheduled_on, a.wet_tonnes, a.dry_tonnes, a.gate_cents,"
        " a.haul_cents, a.vehicle_cents, a.cost_cents, a.co2_kg, a.status,"
        " a.reasons, a.actual_wet_tonnes, a.actual_cost_cents, a.delivered_on"
        " FROM sludge_logistics_assignments a"
        " JOIN sludge_logistics_runs r ON r.code = a.run_code"
        " JOIN sludge_batches b ON b.code = a.batch_code"
        " WHERE (? IS NULL OR b.plant_code = ?)"
        " AND (? IS NULL OR r.week_start >= ?) AND (? IS NULL OR r.week_start <= ?)"
        " ORDER BY r.week_start, a.run_code, a.code",
    ),
}
