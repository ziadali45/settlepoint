"""Schema migrations 63-68: dosing, forecasting, calibration, routes."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        63,
        """
        CREATE TABLE dose_trials (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            parameter TEXT NOT NULL,
            trialled_on TEXT NOT NULL,
            dose_mg_l REAL NOT NULL CHECK (dose_mg_l >= 0),
            flow_m3d REAL NOT NULL CHECK (flow_m3d > 0),
            influent_mg_l REAL NOT NULL CHECK (influent_mg_l > 0),
            effluent_mg_l REAL NOT NULL CHECK (effluent_mg_l >= 0),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_dose_trials_series
            ON dose_trials(plant_code, chemical_code, parameter, trialled_on);
        """,
    ),
    (
        64,
        """
        CREATE TABLE permit_forecast_snapshots (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            as_of TEXT NOT NULL,
            lookback_days INTEGER NOT NULL CHECK (lookback_days > 0),
            horizon_days INTEGER NOT NULL CHECK (horizon_days > 0),
            load_reduction_pct REAL NOT NULL DEFAULT 0
                CHECK (load_reduction_pct >= 0 AND load_reduction_pct <= 90),
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            projected_value REAL,
            slope_per_day REAL,
            headroom_pct REAL,
            breach_date TEXT,
            risk_band TEXT NOT NULL,
            results_used INTEGER NOT NULL CHECK (results_used >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permit_forecast_snapshots_permit
            ON permit_forecast_snapshots(permit_code, parameter, as_of);
        """,
    ),
    (
        65,
        """
        CREATE TABLE calibration_observations (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            observed_on TEXT NOT NULL,
            method TEXT NOT NULL,
            observed_flow_l_s REAL NOT NULL CHECK (observed_flow_l_s > 0),
            modelled_flow_l_s REAL NOT NULL CHECK (modelled_flow_l_s > 0),
            observed_level_m REAL CHECK (observed_level_m >= 0),
            modelled_level_m REAL CHECK (modelled_level_m >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_calibration_observations_pipe
            ON calibration_observations(pipe_code, observed_on);
        CREATE TABLE pipe_roughness_adjustments (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            effective_from TEXT NOT NULL,
            factor REAL NOT NULL CHECK (factor >= 0.5 AND factor <= 2.0),
            basis_observations INTEGER NOT NULL CHECK (basis_observations >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_pipe_roughness_adjustments_pipe
            ON pipe_roughness_adjustments(pipe_code, effective_from);
        """,
    ),
    (
        66,
        """
        CREATE TABLE catchment_daily_flows (
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            read_on TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            peak_flow_m3d REAL CHECK (peak_flow_m3d >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (catchment_code, read_on)
        );
        CREATE INDEX idx_catchment_daily_flows_day
            ON catchment_daily_flows(read_on, catchment_code);
        """,
    ),
    (
        67,
        """
        CREATE TABLE sludge_outlets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            route TEXT NOT NULL,
            distance_km REAL NOT NULL CHECK (distance_km >= 0),
            weekly_capacity_wet_tonnes REAL NOT NULL
                CHECK (weekly_capacity_wet_tonnes > 0),
            gate_fee_cents_per_wet_tonne INTEGER NOT NULL
                CHECK (gate_fee_cents_per_wet_tonne >= 0),
            haul_cents_per_tonne_km INTEGER NOT NULL
                CHECK (haul_cents_per_tonne_km >= 0),
            min_dry_solids_pct REAL NOT NULL
                CHECK (min_dry_solids_pct >= 0 AND min_dry_solids_pct <= 100),
            max_dry_solids_pct REAL NOT NULL
                CHECK (max_dry_solids_pct >= 0 AND max_dry_solids_pct <= 100),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            CHECK (min_dry_solids_pct <= max_dry_solids_pct)
        );
        CREATE INDEX idx_sludge_outlets_plant
            ON sludge_outlets(plant_code, status, route);
        CREATE TABLE sludge_route_plans (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            week_start TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_route_plans_plant
            ON sludge_route_plans(plant_code, week_start, status);
        CREATE TABLE sludge_route_allocations (
            code TEXT PRIMARY KEY,
            plan_code TEXT NOT NULL REFERENCES sludge_route_plans(code),
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            outlet_code TEXT NOT NULL REFERENCES sludge_outlets(code),
            scheduled_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            dry_tonnes REAL NOT NULL CHECK (dry_tonnes > 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            co2_kg REAL NOT NULL CHECK (co2_kg >= 0),
            actual_wet_tonnes REAL CHECK (actual_wet_tonnes > 0),
            actual_cost_cents INTEGER CHECK (actual_cost_cents >= 0),
            delivered_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_allocations_plan
            ON sludge_route_allocations(plan_code, scheduled_on);
        CREATE INDEX idx_sludge_allocations_batch
            ON sludge_route_allocations(batch_code);
        CREATE INDEX idx_sludge_allocations_outlet
            ON sludge_route_allocations(outlet_code, scheduled_on);
        """,
    ),
    (
        68,
        """
        CREATE TABLE wet_weather_profiles (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL UNIQUE REFERENCES plants(code),
            pass_forward_m3h REAL NOT NULL CHECK (pass_forward_m3h > 0),
            dry_weather_flow_m3h REAL NOT NULL
                CHECK (dry_weather_flow_m3h >= 0),
            runoff_coefficient REAL NOT NULL
                CHECK (runoff_coefficient > 0 AND runoff_coefficient <= 1),
            catchment_area_ha REAL CHECK (catchment_area_ha > 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE wet_weather_forecasts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            issued_at TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            duration_hours REAL NOT NULL CHECK (duration_hours > 0),
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            wetness_index REAL NOT NULL
                CHECK (wetness_index >= 0 AND wetness_index <= 1),
            catchment_area_ha REAL NOT NULL CHECK (catchment_area_ha > 0),
            predicted_runoff_m3 REAL NOT NULL CHECK (predicted_runoff_m3 >= 0),
            predicted_peak_m3h REAL NOT NULL CHECK (predicted_peak_m3h >= 0),
            excess_m3 REAL NOT NULL CHECK (excess_m3 >= 0),
            storage_available_m3 REAL NOT NULL
                CHECK (storage_available_m3 >= 0),
            recommendation TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'issued',
            actual_peak_m3h REAL CHECK (actual_peak_m3h >= 0),
            actual_rainfall_mm REAL CHECK (actual_rainfall_mm >= 0),
            observed_at TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_wet_weather_forecasts_plant
            ON wet_weather_forecasts(plant_code, starts_at, status);
        """,
    ),
)
