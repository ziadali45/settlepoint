"""Foundation schema migrations, versions 1-2: core plant, permit,
sample, chemical, work, billing, audit, and sewer network tables.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

_PLANT_OPERATIONS_TABLES = """
        CREATE TABLE plants (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE process_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_m3d REAL NOT NULL CHECK (capacity_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_units_plant ON process_units(plant_code);
        CREATE TABLE assets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            criticality TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'operational',
            installed_on TEXT,
            next_service_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_assets_plant ON assets(plant_code);
        CREATE INDEX idx_assets_service ON assets(next_service_on);
        CREATE TABLE permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            authority TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permits_plant ON permits(plant_code);
        CREATE TABLE permit_limits (
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            PRIMARY KEY (permit_code, parameter, averaging)
        );
        CREATE TABLE samples (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            point TEXT NOT NULL,
            sampled_at TEXT NOT NULL,
            sampler TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_samples_plant_time ON samples(plant_code, sampled_at);
        CREATE TABLE lab_results (
            sample_code TEXT NOT NULL REFERENCES samples(code),
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (sample_code, parameter)
        );
        CREATE TABLE chemicals (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            unit TEXT NOT NULL,
            reorder_level REAL NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
            unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE TABLE chemical_stock (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            PRIMARY KEY (plant_code, chemical_code)
        );
        CREATE TABLE chemical_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plant_code TEXT NOT NULL,
            chemical_code TEXT NOT NULL,
            delta REAL NOT NULL,
            reason TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_movements_plant ON chemical_movements(plant_code, chemical_code);
        """
