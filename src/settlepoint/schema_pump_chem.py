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
    (
        80,
        """
        CREATE TABLE chem_suppliers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            lead_time_days REAL NOT NULL CHECK (lead_time_days > 0),
            contact TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_chem_suppliers_status ON chem_suppliers(status);
        CREATE TABLE chem_supply_contracts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            supplier_code TEXT NOT NULL REFERENCES chem_suppliers(code),
            role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            min_order_qty REAL NOT NULL DEFAULT 0 CHECK (min_order_qty >= 0),
            lead_time_days REAL CHECK (lead_time_days > 0),
            starts_on TEXT NOT NULL,
            ends_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX idx_chem_contracts_plant_chem
            ON chem_supply_contracts(plant_code, chemical_code, status, role);
        CREATE INDEX idx_chem_contracts_supplier
            ON chem_supply_contracts(supplier_code, status);
        CREATE TABLE chem_supply_deliveries (
            code TEXT PRIMARY KEY,
            contract_code TEXT NOT NULL REFERENCES chem_supply_contracts(code),
            ordered_on TEXT NOT NULL,
            promised_on TEXT NOT NULL,
            delivered_on TEXT,
            quantity REAL NOT NULL CHECK (quantity > 0),
            accepted_qty REAL NOT NULL DEFAULT 0 CHECK (accepted_qty >= 0),
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            CHECK (promised_on >= ordered_on),
            CHECK (delivered_on IS NULL OR delivered_on >= ordered_on),
            CHECK (accepted_qty <= quantity)
        );
        CREATE INDEX idx_chem_supply_deliveries_contract
            ON chem_supply_deliveries(contract_code, ordered_on, status);
        """,
    ),
)
