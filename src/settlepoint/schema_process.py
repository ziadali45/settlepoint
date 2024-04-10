"""Process schema migrations, versions 37-46: lifting equipment,
noise, vibration, fire tests, digester readings, chemical deliveries,
recycled water, chlorination, dewatering, and CHP runs.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        37,
        """
        CREATE TABLE lifting_equipment (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            safe_working_load_kg REAL NOT NULL CHECK (safe_working_load_kg > 0),
            lifts_people INTEGER NOT NULL DEFAULT 0 CHECK (lifts_people IN (0, 1)),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE lifting_examinations (
            code TEXT PRIMARY KEY,
            equipment_code TEXT NOT NULL REFERENCES lifting_equipment(code),
            examined_on TEXT NOT NULL,
            examiner TEXT NOT NULL,
            result TEXT NOT NULL,
            defects TEXT NOT NULL DEFAULT '',
            next_due_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_exams_equipment
            ON lifting_examinations(equipment_code, examined_on);
        """,
    ),
    (
        38,
        """
        CREATE TABLE noise_readings (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            measured_on TEXT NOT NULL,
            period TEXT NOT NULL,
            laeq_db REAL NOT NULL CHECK (laeq_db >= 0 AND laeq_db <= 140),
            background_db REAL CHECK (background_db >= 0 AND background_db <= 140),
            source TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_noise_plant ON noise_readings(plant_code, measured_on);
        """,
    ),
    (
        39,
        """
        CREATE TABLE vibration_readings (
            code TEXT PRIMARY KEY,
            asset_code TEXT NOT NULL REFERENCES assets(code),
            measured_on TEXT NOT NULL,
            velocity_mm_s REAL NOT NULL CHECK (velocity_mm_s >= 0),
            bearing_temperature_c REAL
                CHECK (bearing_temperature_c >= 0 AND bearing_temperature_c <= 200),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_vibration_asset
            ON vibration_readings(asset_code, measured_on);
        """,
    ),
    (
        40,
        """
        CREATE TABLE fire_call_points (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            location TEXT NOT NULL,
            zone TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE fire_tests (
            code TEXT PRIMARY KEY,
            call_point_code TEXT NOT NULL REFERENCES fire_call_points(code),
            tested_on TEXT NOT NULL,
            result TEXT NOT NULL,
            sounder_ok INTEGER NOT NULL DEFAULT 1 CHECK (sounder_ok IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fire_tests_point ON fire_tests(call_point_code, tested_on);
        """,
    ),
    (
        41,
        """
        CREATE TABLE digester_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            feed_vs_kg REAL NOT NULL CHECK (feed_vs_kg >= 0),
            gas_m3 REAL NOT NULL CHECK (gas_m3 >= 0),
            methane_pct REAL NOT NULL CHECK (methane_pct >= 0 AND methane_pct <= 100),
            temperature_c REAL NOT NULL CHECK (temperature_c >= 0 AND temperature_c <= 80),
            volatile_acids_mg_l REAL CHECK (volatile_acids_mg_l >= 0),
            alkalinity_mg_l REAL CHECK (alkalinity_mg_l > 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
)
