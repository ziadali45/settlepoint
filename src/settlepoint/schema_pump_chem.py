"""Schema migrations 79-80: pump energy optimisation, chemical supply."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        79,
        """
        CREATE TABLE pump_stations (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            min_flow_m3h REAL NOT NULL CHECK (min_flow_m3h >= 0),
            max_flow_m3h REAL NOT NULL CHECK (max_flow_m3h > 0),
            wet_well_min_m REAL NOT NULL CHECK (wet_well_min_m >= 0),
            wet_well_max_m REAL NOT NULL CHECK (wet_well_max_m > 0),
            max_starts_per_hour INTEGER NOT NULL
                CHECK (max_starts_per_hour > 0),
            static_head_m REAL NOT NULL CHECK (static_head_m >= 0),
            created_at TEXT NOT NULL,
            CHECK (max_flow_m3h > min_flow_m3h),
            CHECK (wet_well_max_m > wet_well_min_m)
        );
        CREATE INDEX idx_pump_stations_plant
            ON pump_stations(plant_code, status);
        CREATE TABLE pump_duty_points (
            code TEXT PRIMARY KEY,
            station_code TEXT NOT NULL REFERENCES pump_stations(code),
            asset_code TEXT NOT NULL REFERENCES assets(code),
            role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            rated_flow_m3h REAL NOT NULL CHECK (rated_flow_m3h > 0),
            rated_head_m REAL NOT NULL CHECK (rated_head_m > 0),
            rated_power_kw REAL NOT NULL CHECK (rated_power_kw > 0),
            min_speed_pct REAL NOT NULL
                CHECK (min_speed_pct > 0 AND min_speed_pct <= 100),
            max_speed_pct REAL NOT NULL
                CHECK (max_speed_pct > 0 AND max_speed_pct <= 110),
            created_at TEXT NOT NULL,
            CHECK (max_speed_pct >= min_speed_pct),
            UNIQUE (station_code, asset_code)
        );
        CREATE INDEX idx_pump_duty_station
            ON pump_duty_points(station_code, status, role);
        CREATE TABLE pump_curve_points (
            duty_code TEXT NOT NULL REFERENCES pump_duty_points(code),
            flow_m3h REAL NOT NULL CHECK (flow_m3h > 0),
            head_m REAL NOT NULL CHECK (head_m > 0),
            efficiency_pct REAL NOT NULL
                CHECK (efficiency_pct > 0 AND efficiency_pct <= 100),
            measured_power_kw REAL CHECK (measured_power_kw > 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (duty_code, flow_m3h)
        );
        CREATE TABLE pump_tariff_windows (
            code TEXT PRIMARY KEY,
            station_code TEXT NOT NULL REFERENCES pump_stations(code),
            name TEXT NOT NULL,
            start_hour INTEGER NOT NULL
                CHECK (start_hour >= 0 AND start_hour <= 23),
            end_hour INTEGER NOT NULL CHECK (end_hour >= 1 AND end_hour <= 24),
            price_millicents_per_kwh INTEGER NOT NULL
                CHECK (price_millicents_per_kwh >= 0),
            created_at TEXT NOT NULL,
            CHECK (end_hour <> start_hour)
        );
        CREATE INDEX idx_pump_tariffs_station
            ON pump_tariff_windows(station_code, start_hour);
        CREATE TABLE pump_optimisation_runs (
            code TEXT PRIMARY KEY,
            station_code TEXT NOT NULL REFERENCES pump_stations(code),
            tariff_code TEXT REFERENCES pump_tariff_windows(code),
            run_on TEXT NOT NULL,
            target_flow_m3h REAL NOT NULL CHECK (target_flow_m3h > 0),
            target_head_m REAL NOT NULL CHECK (target_head_m > 0),
            hours REAL NOT NULL CHECK (hours > 0),
            wet_well_level_m REAL NOT NULL CHECK (wet_well_level_m >= 0),
            starts_this_hour INTEGER NOT NULL CHECK (starts_this_hour >= 0),
            speed_setpoint_pct REAL NOT NULL CHECK (speed_setpoint_pct > 0),
            predicted_power_kw REAL NOT NULL CHECK (predicted_power_kw >= 0),
            predicted_energy_kwh REAL NOT NULL
                CHECK (predicted_energy_kwh >= 0),
            volume_m3 REAL NOT NULL CHECK (volume_m3 > 0),
            specific_energy_kwh_per_m3 REAL NOT NULL
                CHECK (specific_energy_kwh_per_m3 >= 0),
            specific_energy_per_m_head REAL NOT NULL
                CHECK (specific_energy_per_m_head >= 0),
            baseline_energy_kwh REAL NOT NULL CHECK (baseline_energy_kwh >= 0),
            savings_kwh REAL NOT NULL,
            savings_cents INTEGER NOT NULL,
            energy_cost_cents INTEGER NOT NULL CHECK (energy_cost_cents >= 0),
            verdict TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_pump_runs_station
            ON pump_optimisation_runs(station_code, run_on);
        CREATE TABLE pump_run_selections (
            run_code TEXT NOT NULL REFERENCES pump_optimisation_runs(code),
            duty_code TEXT NOT NULL REFERENCES pump_duty_points(code),
            role TEXT NOT NULL,
            speed_pct REAL NOT NULL CHECK (speed_pct > 0),
            flow_m3h REAL NOT NULL CHECK (flow_m3h > 0),
            power_kw REAL NOT NULL CHECK (power_kw >= 0),
            efficiency_pct REAL NOT NULL
                CHECK (efficiency_pct > 0 AND efficiency_pct <= 100),
            PRIMARY KEY (run_code, duty_code)
        );
        """,
    ),
)
