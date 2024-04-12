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
    (
        49,
        """
        CREATE TABLE flow_meters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            range_max_m3h REAL NOT NULL CHECK (range_max_m3h > 0),
            accuracy_pct REAL NOT NULL DEFAULT 2
                CHECK (accuracy_pct > 0 AND accuracy_pct <= 50),
            calibration_interval_days INTEGER NOT NULL DEFAULT 365
                CHECK (calibration_interval_days > 0),
            installed_on TEXT,
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE flow_meter_checks (
            code TEXT PRIMARY KEY,
            meter_code TEXT NOT NULL REFERENCES flow_meters(code),
            checked_on TEXT NOT NULL,
            check_kind TEXT NOT NULL,
            reference_m3h REAL NOT NULL CHECK (reference_m3h > 0),
            meter_m3h REAL NOT NULL CHECK (meter_m3h >= 0),
            result TEXT NOT NULL,
            technician TEXT NOT NULL DEFAULT '',
            next_due_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flow_meter_checks_meter
            ON flow_meter_checks(meter_code, checked_on);
        """,
    ),
    (
        50,
        """
        CREATE TABLE membrane_trains (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            membrane_area_m2 REAL NOT NULL CHECK (membrane_area_m2 > 0),
            design_flux_lmh REAL NOT NULL CHECK (design_flux_lmh > 0),
            max_tmp_kpa REAL NOT NULL CHECK (max_tmp_kpa > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE membrane_readings (
            train_code TEXT NOT NULL REFERENCES membrane_trains(code),
            read_on TEXT NOT NULL,
            permeate_m3 REAL NOT NULL CHECK (permeate_m3 >= 0),
            feed_m3 REAL NOT NULL CHECK (feed_m3 >= 0),
            tmp_kpa REAL NOT NULL CHECK (tmp_kpa >= 0),
            temperature_c REAL NOT NULL DEFAULT 20
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            run_hours REAL NOT NULL DEFAULT 24
                CHECK (run_hours > 0 AND run_hours <= 24),
            turbidity_ntu REAL CHECK (turbidity_ntu >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (train_code, read_on)
        );
        CREATE TABLE membrane_cleans (
            code TEXT PRIMARY KEY,
            train_code TEXT NOT NULL REFERENCES membrane_trains(code),
            cleaned_on TEXT NOT NULL,
            clean_kind TEXT NOT NULL,
            chemical TEXT NOT NULL DEFAULT '',
            permeability_before REAL CHECK (permeability_before >= 0),
            permeability_after REAL CHECK (permeability_after >= 0),
            downtime_hours REAL NOT NULL DEFAULT 0
                CHECK (downtime_hours >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_membrane_cleans_train
            ON membrane_cleans(train_code, cleaned_on);
        """,
    ),
    (
        51,
        """
        CREATE TABLE grease_traps (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            premises TEXT NOT NULL,
            trap_capacity_litres REAL NOT NULL
                CHECK (trap_capacity_litres > 0),
            service_interval_days INTEGER NOT NULL DEFAULT 90
                CHECK (service_interval_days > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE fog_inspections (
            code TEXT PRIMARY KEY,
            trap_code TEXT NOT NULL REFERENCES grease_traps(code),
            inspected_on TEXT NOT NULL,
            grease_depth_pct REAL NOT NULL
                CHECK (grease_depth_pct >= 0 AND grease_depth_pct <= 100),
            result TEXT NOT NULL,
            inspector TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fog_inspections_trap
            ON fog_inspections(trap_code, inspected_on);
        CREATE TABLE fog_services (
            code TEXT PRIMARY KEY,
            trap_code TEXT NOT NULL REFERENCES grease_traps(code),
            serviced_on TEXT NOT NULL,
            volume_removed_litres REAL NOT NULL
                CHECK (volume_removed_litres >= 0),
            contractor TEXT NOT NULL DEFAULT '',
            disposal_route TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_fog_services_trap
            ON fog_services(trap_code, serviced_on);
        """,
    ),
    (
        52,
        """
        CREATE TABLE lining_projects (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            contractor TEXT NOT NULL DEFAULT '',
            budget_cents INTEGER NOT NULL DEFAULT 0
                CHECK (budget_cents >= 0),
            planned_start TEXT,
            planned_end TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE TABLE lining_runs (
            code TEXT PRIMARY KEY,
            project_code TEXT NOT NULL REFERENCES lining_projects(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            method TEXT NOT NULL,
            length_m REAL NOT NULL CHECK (length_m > 0),
            liner_diameter_mm INTEGER NOT NULL
                CHECK (liner_diameter_mm > 0),
            installed_on TEXT,
            cured_on TEXT,
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lining_runs_project
            ON lining_runs(project_code, status);
        CREATE TABLE lining_qa_tests (
            code TEXT PRIMARY KEY,
            run_code TEXT NOT NULL REFERENCES lining_runs(code),
            tested_on TEXT NOT NULL,
            test_kind TEXT NOT NULL,
            result TEXT NOT NULL,
            measured_value REAL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lining_qa_run
            ON lining_qa_tests(run_code, tested_on);
        """,
    ),
    (
        53,
        """
        CREATE TABLE lab_sla_policies (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            turnaround_hours REAL NOT NULL CHECK (turnaround_hours > 0),
            priority TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_sla_policies_plant
            ON lab_sla_policies(plant_code, priority, effective_from);
        CREATE TABLE lab_jobs (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            policy_code TEXT NOT NULL REFERENCES lab_sla_policies(code),
            sample_ref TEXT NOT NULL,
            parameter TEXT NOT NULL,
            priority TEXT NOT NULL,
            turnaround_hours REAL NOT NULL CHECK (turnaround_hours > 0),
            received_at TEXT NOT NULL,
            due_at TEXT NOT NULL,
            started_at TEXT,
            reported_at TEXT,
            cancelled_at TEXT,
            status TEXT NOT NULL DEFAULT 'received',
            analyst TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_jobs_plant
            ON lab_jobs(plant_code, status, due_at);
        """,
    ),
)
