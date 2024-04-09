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
)
