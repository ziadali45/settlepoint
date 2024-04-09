"""Safety schema migrations, versions 29-36: generator tests,
confined-space entry permits, UV readings, screenings, bund
inspections, septage, flood defences, and legionella outlets.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        29,
        """
        CREATE TABLE generator_tests (
            code TEXT PRIMARY KEY,
            asset_code TEXT NOT NULL REFERENCES assets(code),
            tested_on TEXT NOT NULL,
            load_pct REAL NOT NULL CHECK (load_pct >= 0 AND load_pct <= 110),
            duration_min REAL NOT NULL CHECK (duration_min > 0),
            fuel_litres REAL NOT NULL DEFAULT 0 CHECK (fuel_litres >= 0),
            fuel_tank_litres REAL CHECK (fuel_tank_litres > 0),
            started_ok INTEGER NOT NULL DEFAULT 1 CHECK (started_ok IN (0, 1)),
            transferred INTEGER NOT NULL DEFAULT 0 CHECK (transferred IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_gen_tests_asset ON generator_tests(asset_code, tested_on);
        """,
    ),
    (
        30,
        """
        CREATE TABLE entry_permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            work TEXT NOT NULL,
            entrants INTEGER NOT NULL CHECK (entrants >= 1),
            attendant TEXT NOT NULL,
            rescue_plan TEXT NOT NULL,
            oxygen_pct REAL NOT NULL CHECK (oxygen_pct >= 0 AND oxygen_pct <= 100),
            h2s_ppm REAL NOT NULL CHECK (h2s_ppm >= 0),
            lel_pct REAL NOT NULL CHECK (lel_pct >= 0 AND lel_pct <= 100),
            valid_from TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued',
            closed_at TEXT,
            close_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_entry_permits_plant ON entry_permits(plant_code, status);
        """,
    ),
    (
        31,
        """
        CREATE TABLE uv_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            uvt_pct REAL NOT NULL CHECK (uvt_pct > 0 AND uvt_pct <= 100),
            dose_mj_cm2 REAL NOT NULL CHECK (dose_mj_cm2 >= 0),
            lamps_on INTEGER NOT NULL CHECK (lamps_on >= 0),
            lamps_total INTEGER NOT NULL CHECK (lamps_total > 0),
            lamp_power_kw REAL NOT NULL DEFAULT 0 CHECK (lamp_power_kw >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        32,
        """
        CREATE TABLE screenings_loads (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            kind TEXT NOT NULL,
            removed_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            washed INTEGER NOT NULL DEFAULT 0 CHECK (washed IN (0, 1)),
            destination TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_screenings_plant ON screenings_loads(plant_code, removed_on);
        """,
    ),
    (
        33,
        """
        CREATE TABLE bund_inspections (
            code TEXT PRIMARY KEY,
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            inspected_on TEXT NOT NULL,
            bund_capacity_litres REAL NOT NULL CHECK (bund_capacity_litres > 0),
            largest_container_litres REAL NOT NULL
                CHECK (largest_container_litres > 0),
            integrity_ok INTEGER NOT NULL DEFAULT 1 CHECK (integrity_ok IN (0, 1)),
            rainwater_present INTEGER NOT NULL DEFAULT 0
                CHECK (rainwater_present IN (0, 1)),
            defects TEXT NOT NULL DEFAULT '',
            next_due_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_bund_chemical ON bund_inspections(chemical_code, inspected_on);
        """,
    ),
    (
        34,
        """
        CREATE TABLE septage_loads (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            haulier TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            received_on TEXT NOT NULL,
            volume_m3 REAL NOT NULL CHECK (volume_m3 > 0),
            bod_mg_l REAL CHECK (bod_mg_l >= 0),
            charge_cents INTEGER NOT NULL DEFAULT 0 CHECK (charge_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_septage_plant ON septage_loads(plant_code, received_on);
        """,
    ),
    (
        35,
        """
        CREATE TABLE flood_defences (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            crest_level_m REAL NOT NULL,
            design_flood_level_m REAL NOT NULL,
            condition_grade INTEGER NOT NULL DEFAULT 3
                CHECK (condition_grade BETWEEN 1 AND 5),
            last_inspected_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flood_plant ON flood_defences(plant_code);
        """,
    ),
    (
        36,
        """
        CREATE TABLE water_outlets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            kind TEXT NOT NULL,
            flush_interval_days INTEGER NOT NULL DEFAULT 7
                CHECK (flush_interval_days > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE outlet_flushes (
            code TEXT PRIMARY KEY,
            outlet_code TEXT NOT NULL REFERENCES water_outlets(code),
            flushed_on TEXT NOT NULL,
            temperature_c REAL CHECK (temperature_c >= 0 AND temperature_c <= 100),
            flushed_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flushes_outlet ON outlet_flushes(outlet_code, flushed_on);
        """,
    ),
)
