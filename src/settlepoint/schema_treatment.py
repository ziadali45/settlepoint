"""Treatment schema migrations, versions 47-53: nutrient removal,
storm tanks, flow meters, membranes, grease traps, sewer lining, and
laboratory turnaround policies.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        47,
        """
        CREATE TABLE nutrient_targets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            effective_from TEXT NOT NULL,
            tn_limit_mg_l REAL NOT NULL CHECK (tn_limit_mg_l > 0),
            tp_limit_mg_l REAL NOT NULL CHECK (tp_limit_mg_l > 0),
            ammonia_limit_mg_l REAL NOT NULL CHECK (ammonia_limit_mg_l > 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_nutrient_targets_plant
            ON nutrient_targets(plant_code, effective_from);
        CREATE TABLE nutrient_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            influent_tn_mg_l REAL NOT NULL CHECK (influent_tn_mg_l >= 0),
            effluent_tn_mg_l REAL NOT NULL CHECK (effluent_tn_mg_l >= 0),
            influent_ammonia_mg_l REAL NOT NULL
                CHECK (influent_ammonia_mg_l >= 0),
            effluent_ammonia_mg_l REAL NOT NULL
                CHECK (effluent_ammonia_mg_l >= 0),
            influent_tp_mg_l REAL NOT NULL CHECK (influent_tp_mg_l >= 0),
            effluent_tp_mg_l REAL NOT NULL CHECK (effluent_tp_mg_l >= 0),
            influent_cod_mg_l REAL CHECK (influent_cod_mg_l >= 0),
            temperature_c REAL NOT NULL DEFAULT 15
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            anoxic_do_mg_l REAL CHECK (anoxic_do_mg_l >= 0),
            aerobic_do_mg_l REAL CHECK (aerobic_do_mg_l >= 0),
            internal_recycle_ratio REAL
                CHECK (internal_recycle_ratio >= 0),
            carbon_dose_kg REAL NOT NULL DEFAULT 0
                CHECK (carbon_dose_kg >= 0),
            ferric_dose_kg REAL NOT NULL DEFAULT 0
                CHECK (ferric_dose_kg >= 0),
            alkalinity_mg_l REAL CHECK (alkalinity_mg_l >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        48,
        """
        CREATE TABLE storm_tanks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            capacity_m3 REAL NOT NULL CHECK (capacity_m3 > 0),
            surface_area_m2 REAL CHECK (surface_area_m2 > 0),
            max_emptying_rate_m3h REAL NOT NULL
                CHECK (max_emptying_rate_m3h > 0),
            empty_within_hours REAL NOT NULL DEFAULT 24
                CHECK (empty_within_hours > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE storm_tank_events (
            code TEXT PRIMARY KEY,
            tank_code TEXT NOT NULL REFERENCES storm_tanks(code),
            kind TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            volume_m3 REAL NOT NULL DEFAULT 0 CHECK (volume_m3 >= 0),
            level_before_m3 REAL NOT NULL DEFAULT 0
                CHECK (level_before_m3 >= 0),
            level_after_m3 REAL NOT NULL DEFAULT 0
                CHECK (level_after_m3 >= 0),
            rainfall_mm REAL CHECK (rainfall_mm >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_storm_tank_events_tank
            ON storm_tank_events(tank_code, started_at);
        """,
    ),
)
