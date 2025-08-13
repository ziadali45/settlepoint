"""Schema migrations 93-94: sludge storage, haul fleet, logistics runs.

93 adds the physical side: storage units (silos, tanks, bays,
lagoons) with dated level readings, and the haul vehicle fleet with
per-day availability. 94 adds optimisation runs: a run freezes its
objective and inputs, and every assignment row it produces, including
explicit unassigned rows for tonnage the heuristic could not place.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        87,
        """
        CREATE TABLE sludge_storage_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_wet_tonnes REAL NOT NULL CHECK (capacity_wet_tonnes > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_storage_plant
            ON sludge_storage_units(plant_code, status, kind);
        CREATE TABLE sludge_storage_levels (
            code TEXT PRIMARY KEY,
            storage_code TEXT NOT NULL REFERENCES sludge_storage_units(code),
            read_on TEXT NOT NULL,
            level_wet_tonnes REAL NOT NULL CHECK (level_wet_tonnes >= 0),
            source TEXT NOT NULL DEFAULT 'measured',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_sludge_storage_levels_day
            ON sludge_storage_levels(storage_code, read_on);
        CREATE INDEX idx_sludge_storage_levels_read
            ON sludge_storage_levels(read_on, storage_code);
        CREATE TABLE sludge_haul_vehicles (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            capacity_wet_tonnes REAL NOT NULL CHECK (capacity_wet_tonnes > 0),
            min_dry_solids_pct REAL NOT NULL CHECK (min_dry_solids_pct >= 0),
            max_dry_solids_pct REAL NOT NULL
                CHECK (max_dry_solids_pct >= min_dry_solids_pct
                    AND max_dry_solids_pct <= 100),
            fixed_cents_per_load INTEGER NOT NULL DEFAULT 0
                CHECK (fixed_cents_per_load >= 0),
            cost_cents_per_km INTEGER NOT NULL DEFAULT 0
                CHECK (cost_cents_per_km >= 0),
            co2_kg_per_km REAL NOT NULL DEFAULT 0 CHECK (co2_kg_per_km >= 0),
            max_loads_per_day INTEGER NOT NULL DEFAULT 1
                CHECK (max_loads_per_day > 0),
            status TEXT NOT NULL DEFAULT 'available',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_haul_vehicles_plant
            ON sludge_haul_vehicles(plant_code, status);
        CREATE TABLE sludge_vehicle_availability (
            code TEXT PRIMARY KEY,
            vehicle_code TEXT NOT NULL REFERENCES sludge_haul_vehicles(code),
            available_on TEXT NOT NULL,
            loads_available INTEGER NOT NULL CHECK (loads_available >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_sludge_vehicle_availability_day
            ON sludge_vehicle_availability(vehicle_code, available_on);
        """,
    ),
    (
        88,
        """
        CREATE TABLE sludge_logistics_runs (
            code TEXT PRIMARY KEY,
            plant_code TEXT REFERENCES plants(code),
            week_start TEXT NOT NULL,
            objective TEXT NOT NULL DEFAULT 'cost',
            carbon_cents_per_kg INTEGER NOT NULL DEFAULT 0
                CHECK (carbon_cents_per_kg >= 0),
            status TEXT NOT NULL DEFAULT 'draft',
            built_at TEXT,
            frozen_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_logistics_runs_week
            ON sludge_logistics_runs(week_start, status, plant_code);
        CREATE TABLE sludge_logistics_assignments (
            code TEXT PRIMARY KEY,
            run_code TEXT NOT NULL REFERENCES sludge_logistics_runs(code),
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            outlet_code TEXT REFERENCES sludge_outlets(code),
            vehicle_code TEXT REFERENCES sludge_haul_vehicles(code),
            load_code TEXT,
            scheduled_on TEXT,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            dry_tonnes REAL NOT NULL CHECK (dry_tonnes >= 0),
            gate_cents INTEGER NOT NULL DEFAULT 0 CHECK (gate_cents >= 0),
            haul_cents INTEGER NOT NULL DEFAULT 0 CHECK (haul_cents >= 0),
            vehicle_cents INTEGER NOT NULL DEFAULT 0 CHECK (vehicle_cents >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            co2_kg REAL NOT NULL DEFAULT 0 CHECK (co2_kg >= 0),
            status TEXT NOT NULL DEFAULT 'assigned',
            reasons TEXT NOT NULL DEFAULT '',
            actual_wet_tonnes REAL CHECK (actual_wet_tonnes IS NULL
                OR actual_wet_tonnes > 0),
            actual_cost_cents INTEGER CHECK (actual_cost_cents IS NULL
                OR actual_cost_cents >= 0),
            delivered_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_logistics_assign_run
            ON sludge_logistics_assignments(run_code, status, scheduled_on);
        CREATE INDEX idx_sludge_logistics_assign_batch
            ON sludge_logistics_assignments(batch_code, status);
        CREATE INDEX idx_sludge_logistics_assign_vehicle
            ON sludge_logistics_assignments(vehicle_code, scheduled_on);
        """,
    ),
)
