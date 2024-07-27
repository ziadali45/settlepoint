"""Schema migrations 71-72: drought low-flow and CSO spill forecasting."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        71,
        """
        CREATE TABLE drought_plans (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL UNIQUE REFERENCES catchments(code),
            normal_flow_m3d REAL NOT NULL CHECK (normal_flow_m3d > 0),
            watch_flow_m3d REAL NOT NULL CHECK (watch_flow_m3d > 0),
            restriction_flow_m3d REAL NOT NULL
                CHECK (restriction_flow_m3d > 0),
            severe_flow_m3d REAL NOT NULL CHECK (severe_flow_m3d > 0),
            trunk_diameter_mm INTEGER NOT NULL
                CHECK (trunk_diameter_mm > 0),
            min_velocity_ms REAL NOT NULL CHECK (min_velocity_ms > 0),
            expected_per_capita_lpd REAL NOT NULL
                CHECK (expected_per_capita_lpd > 0),
            current_stage TEXT NOT NULL DEFAULT 'normal',
            stage_since TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (severe_flow_m3d < restriction_flow_m3d),
            CHECK (restriction_flow_m3d < watch_flow_m3d),
            CHECK (watch_flow_m3d < normal_flow_m3d)
        );
        CREATE TABLE drought_observations (
            code TEXT PRIMARY KEY,
            plan_code TEXT NOT NULL REFERENCES drought_plans(code),
            observed_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 45),
            flushed INTEGER NOT NULL DEFAULT 0 CHECK (flushed IN (0, 1)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (plan_code, observed_on)
        );
        CREATE INDEX idx_drought_observations_plan
            ON drought_observations(plan_code, observed_on);
        CREATE TABLE drought_stage_changes (
            code TEXT PRIMARY KEY,
            plan_code TEXT NOT NULL REFERENCES drought_plans(code),
            changed_on TEXT NOT NULL,
            from_stage TEXT NOT NULL,
            to_stage TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_drought_stage_changes_plan
            ON drought_stage_changes(plan_code, changed_on);
        """,
    ),
    (
        72,
        """
        CREATE TABLE cso_profiles (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL UNIQUE REFERENCES catchments(code),
            receiving_water TEXT NOT NULL DEFAULT '',
            pass_forward_m3h REAL NOT NULL CHECK (pass_forward_m3h > 0),
            dry_weather_flow_m3h REAL NOT NULL
                CHECK (dry_weather_flow_m3h >= 0),
            storage_m3 REAL NOT NULL CHECK (storage_m3 >= 0),
            runoff_coefficient REAL NOT NULL
                CHECK (runoff_coefficient > 0 AND runoff_coefficient <= 1),
            consent_spills_per_year INTEGER NOT NULL
                CHECK (consent_spills_per_year >= 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (dry_weather_flow_m3h < pass_forward_m3h)
        );
        CREATE TABLE cso_forecasts (
            code TEXT PRIMARY KEY,
            profile_code TEXT NOT NULL REFERENCES cso_profiles(code),
            issued_at TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            duration_hours REAL NOT NULL CHECK (duration_hours > 0),
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            wetness_index REAL NOT NULL
                CHECK (wetness_index >= 0 AND wetness_index <= 1),
            predicted_runoff_m3 REAL NOT NULL
                CHECK (predicted_runoff_m3 >= 0),
            predicted_spill_m3 REAL NOT NULL
                CHECK (predicted_spill_m3 >= 0),
            spill_probability_pct REAL NOT NULL
                CHECK (spill_probability_pct >= 0
                    AND spill_probability_pct <= 100),
            severity_band TEXT NOT NULL,
            expected_duration_hours REAL NOT NULL
                CHECK (expected_duration_hours >= 0),
            headroom_m3 REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued',
            overflow_event_code TEXT REFERENCES overflow_events(code),
            actual_spill_m3 REAL CHECK (actual_spill_m3 >= 0),
            actual_duration_hours REAL CHECK (actual_duration_hours >= 0),
            spilled INTEGER CHECK (spilled IN (0, 1)),
            verified_at TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_cso_forecasts_profile
            ON cso_forecasts(profile_code, starts_at, status);
        CREATE INDEX idx_cso_forecasts_event
            ON cso_forecasts(overflow_event_code);
        """,
    ),
)
