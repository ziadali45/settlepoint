"""Schema migrations 69-70: CHP dispatch and digester heat recovery."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        69,
        """
        CREATE TABLE chp_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            capacity_kw REAL NOT NULL CHECK (capacity_kw > 0),
            min_load_pct REAL NOT NULL CHECK (min_load_pct > 0 AND min_load_pct <= 100),
            min_run_hours INTEGER NOT NULL CHECK (min_run_hours >= 1 AND min_run_hours <= 24),
            start_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (start_cost_cents >= 0),
            heat_ratio REAL NOT NULL CHECK (heat_ratio > 0 AND heat_ratio <= 3),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_chp_units_plant ON chp_units(plant_code, status);
        CREATE TABLE chp_unit_curve (
            unit_code TEXT NOT NULL REFERENCES chp_units(code),
            load_pct REAL NOT NULL CHECK (load_pct > 0 AND load_pct <= 100),
            efficiency_pct REAL NOT NULL
                CHECK (efficiency_pct > 0 AND efficiency_pct <= 70),
            PRIMARY KEY (unit_code, load_pct)
        );
        CREATE TABLE dispatch_plans (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            plan_on TEXT NOT NULL,
            gas_available_m3 REAL NOT NULL CHECK (gas_available_m3 >= 0),
            methane_pct REAL NOT NULL CHECK (methane_pct >= 0 AND methane_pct <= 100),
            heat_demand_kwh REAL NOT NULL CHECK (heat_demand_kwh >= 0),
            site_demand_kwh REAL NOT NULL CHECK (site_demand_kwh >= 0),
            import_millicents_per_kwh INTEGER NOT NULL
                CHECK (import_millicents_per_kwh >= 0),
            export_millicents_per_kwh INTEGER NOT NULL
                CHECK (export_millicents_per_kwh >= 0),
            peak_import_millicents_per_kwh INTEGER
                CHECK (peak_import_millicents_per_kwh >= 0),
            peak_start_hour INTEGER CHECK (peak_start_hour >= 0 AND peak_start_hour <= 23),
            peak_end_hour INTEGER CHECK (peak_end_hour >= 1 AND peak_end_hour <= 24),
            heat_value_millicents_per_kwh INTEGER NOT NULL
                CHECK (heat_value_millicents_per_kwh >= 0),
            generation_kwh REAL NOT NULL CHECK (generation_kwh >= 0),
            heat_useful_kwh REAL NOT NULL CHECK (heat_useful_kwh >= 0),
            unmet_heat_kwh REAL NOT NULL CHECK (unmet_heat_kwh >= 0),
            gas_used_m3 REAL NOT NULL CHECK (gas_used_m3 >= 0),
            import_kwh REAL NOT NULL CHECK (import_kwh >= 0),
            export_kwh REAL NOT NULL CHECK (export_kwh >= 0),
            start_count INTEGER NOT NULL CHECK (start_count >= 0),
            start_cost_cents INTEGER NOT NULL CHECK (start_cost_cents >= 0),
            import_cost_cents INTEGER NOT NULL CHECK (import_cost_cents >= 0),
            export_revenue_cents INTEGER NOT NULL CHECK (export_revenue_cents >= 0),
            heat_value_cents INTEGER NOT NULL CHECK (heat_value_cents >= 0),
            net_cents INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_dispatch_plans_plant ON dispatch_plans(plant_code, plan_on);
        CREATE TABLE dispatch_slots (
            plan_code TEXT NOT NULL REFERENCES dispatch_plans(code),
            unit_code TEXT NOT NULL REFERENCES chp_units(code),
            hour INTEGER NOT NULL CHECK (hour >= 0 AND hour <= 23),
            load_kw REAL NOT NULL CHECK (load_kw > 0),
            electricity_kwh REAL NOT NULL CHECK (electricity_kwh > 0),
            heat_kwh REAL NOT NULL CHECK (heat_kwh >= 0),
            gas_m3 REAL NOT NULL CHECK (gas_m3 >= 0),
            PRIMARY KEY (plan_code, unit_code, hour)
        );
        CREATE TABLE dispatch_actuals (
            plan_code TEXT PRIMARY KEY REFERENCES dispatch_plans(code),
            gas_used_m3 REAL NOT NULL CHECK (gas_used_m3 >= 0),
            electricity_kwh REAL NOT NULL CHECK (electricity_kwh >= 0),
            heat_kwh REAL NOT NULL CHECK (heat_kwh >= 0),
            import_kwh REAL NOT NULL CHECK (import_kwh >= 0),
            export_kwh REAL NOT NULL CHECK (export_kwh >= 0),
            starts INTEGER NOT NULL CHECK (starts >= 0),
            start_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (start_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        """,
    ),
    (
        70,
        """
        CREATE TABLE heat_sources (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_kw REAL NOT NULL CHECK (capacity_kw > 0),
            recovery_efficiency_pct REAL NOT NULL
                CHECK (recovery_efficiency_pct > 0 AND recovery_efficiency_pct <= 100),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_heat_sources_plant ON heat_sources(plant_code, status);
        CREATE TABLE heat_sinks (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            demand_kw REAL NOT NULL CHECK (demand_kw > 0),
            priority INTEGER NOT NULL DEFAULT 3 CHECK (priority >= 1 AND priority <= 5),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_heat_sinks_plant ON heat_sinks(plant_code, status, priority);
        CREATE TABLE heat_days (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            ambient_temp_c REAL NOT NULL
                CHECK (ambient_temp_c >= -30 AND ambient_temp_c <= 50),
            jacket_kwh REAL NOT NULL DEFAULT 0 CHECK (jacket_kwh >= 0),
            exhaust_kwh REAL NOT NULL DEFAULT 0 CHECK (exhaust_kwh >= 0),
            effluent_kwh REAL NOT NULL DEFAULT 0 CHECK (effluent_kwh >= 0),
            sludge_demand_kwh REAL NOT NULL DEFAULT 0 CHECK (sludge_demand_kwh >= 0),
            building_demand_kwh REAL NOT NULL DEFAULT 0
                CHECK (building_demand_kwh >= 0),
            other_demand_kwh REAL NOT NULL DEFAULT 0 CHECK (other_demand_kwh >= 0),
            boiler_heat_kwh REAL NOT NULL DEFAULT 0 CHECK (boiler_heat_kwh >= 0),
            boiler_efficiency_pct REAL NOT NULL DEFAULT 85
                CHECK (boiler_efficiency_pct > 0 AND boiler_efficiency_pct <= 100),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
)
