"""Schema migrations 85-86: laboratory capacity and method validation."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        85,
        """
        CREATE TABLE lab_resources (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            method_group TEXT NOT NULL,
            daily_capacity INTEGER NOT NULL CHECK (daily_capacity > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_resources_plant
            ON lab_resources(plant_code, method_group, status);
        CREATE TABLE lab_analysts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            daily_capacity INTEGER NOT NULL CHECK (daily_capacity > 0),
            overtime_cents_per_hour INTEGER NOT NULL DEFAULT 0
                CHECK (overtime_cents_per_hour >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_analysts_plant
            ON lab_analysts(plant_code, status);
        CREATE TABLE lab_analyst_skills (
            analyst_code TEXT NOT NULL REFERENCES lab_analysts(code),
            method_group TEXT NOT NULL,
            proficiency INTEGER NOT NULL
                CHECK (proficiency >= 1 AND proficiency <= 3),
            certified_on TEXT NOT NULL,
            expires_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (analyst_code, method_group),
            CHECK (expires_on IS NULL OR expires_on >= certified_on)
        );
        CREATE TABLE lab_shifts (
            code TEXT PRIMARY KEY,
            analyst_code TEXT NOT NULL REFERENCES lab_analysts(code),
            shift_date TEXT NOT NULL,
            shift_name TEXT NOT NULL,
            hours REAL NOT NULL CHECK (hours > 0 AND hours <= 24),
            status TEXT NOT NULL DEFAULT 'rostered',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_lab_shifts_day
            ON lab_shifts(analyst_code, shift_date, shift_name);
        CREATE INDEX idx_lab_shifts_date ON lab_shifts(shift_date, status);
        CREATE TABLE lab_capacity_days (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            method_group TEXT NOT NULL,
            day TEXT NOT NULL,
            demand_samples INTEGER NOT NULL CHECK (demand_samples >= 0),
            completed_samples INTEGER NOT NULL CHECK (completed_samples >= 0),
            backlog_samples INTEGER NOT NULL CHECK (backlog_samples >= 0),
            overtime_cents INTEGER NOT NULL DEFAULT 0
                CHECK (overtime_cents >= 0),
            outsourced_samples INTEGER NOT NULL DEFAULT 0
                CHECK (outsourced_samples >= 0),
            outsource_cents INTEGER NOT NULL DEFAULT 0
                CHECK (outsource_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_lab_capacity_days_unique
            ON lab_capacity_days(plant_code, method_group, day);
        CREATE INDEX idx_lab_capacity_days_plant
            ON lab_capacity_days(plant_code, day, method_group);
        """,
    ),
    (
        86,
        """
        CREATE TABLE lab_methods (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            parameter TEXT NOT NULL,
            method_group TEXT NOT NULL,
            technique TEXT NOT NULL,
            version_label TEXT NOT NULL DEFAULT '1',
            status TEXT NOT NULL DEFAULT 'draft',
            unit TEXT NOT NULL,
            reporting_limit REAL NOT NULL CHECK (reporting_limit > 0),
            qc_target REAL NOT NULL,
            qc_sd REAL NOT NULL CHECK (qc_sd > 0),
            review_interval_days INTEGER NOT NULL
                CHECK (review_interval_days > 0),
            last_reviewed_on TEXT,
            next_review_on TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_methods_plant
            ON lab_methods(plant_code, status, method_group);
        CREATE INDEX idx_lab_methods_review ON lab_methods(next_review_on, status);
        CREATE TABLE lab_validation_studies (
            code TEXT PRIMARY KEY,
            method_code TEXT NOT NULL REFERENCES lab_methods(code),
            studied_on TEXT NOT NULL,
            kind TEXT NOT NULL,
            analyst TEXT NOT NULL DEFAULT '',
            replicates INTEGER NOT NULL CHECK (replicates > 0),
            slope REAL,
            intercept REAL,
            r_squared REAL CHECK (r_squared IS NULL
                OR (r_squared >= 0 AND r_squared <= 1)),
            lod REAL CHECK (lod IS NULL OR lod >= 0),
            loq REAL CHECK (loq IS NULL OR loq >= 0),
            recovery_pct REAL CHECK (recovery_pct IS NULL OR recovery_pct >= 0),
            rsd_pct REAL CHECK (rsd_pct IS NULL OR rsd_pct >= 0),
            verdict TEXT NOT NULL,
            problems TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (lod IS NULL OR loq IS NULL OR loq >= lod)
        );
        CREATE INDEX idx_lab_validation_method
            ON lab_validation_studies(method_code, studied_on, kind);
        CREATE TABLE lab_uncertainty_budgets (
            code TEXT PRIMARY KEY,
            method_code TEXT NOT NULL REFERENCES lab_methods(code),
            assessed_on TEXT NOT NULL,
            measurand_value REAL NOT NULL,
            coverage_factor REAL NOT NULL DEFAULT 2 CHECK (coverage_factor > 0),
            combined_uncertainty REAL NOT NULL DEFAULT 0
                CHECK (combined_uncertainty >= 0),
            expanded_uncertainty REAL NOT NULL DEFAULT 0
                CHECK (expanded_uncertainty >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_uncertainty_method
            ON lab_uncertainty_budgets(method_code, assessed_on);
        CREATE TABLE lab_uncertainty_components (
            budget_code TEXT NOT NULL REFERENCES lab_uncertainty_budgets(code),
            name TEXT NOT NULL,
            distribution TEXT NOT NULL,
            input_value REAL NOT NULL CHECK (input_value >= 0),
            sensitivity REAL NOT NULL DEFAULT 1 CHECK (sensitivity > 0),
            standard_uncertainty REAL NOT NULL CHECK (standard_uncertainty >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (budget_code, name)
        );
        CREATE TABLE lab_qc_results (
            code TEXT PRIMARY KEY,
            method_code TEXT NOT NULL REFERENCES lab_methods(code),
            measured_on TEXT NOT NULL,
            measured_value REAL NOT NULL,
            z_score REAL NOT NULL,
            verdict TEXT NOT NULL,
            rules TEXT NOT NULL DEFAULT '',
            analyst TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_lab_qc_method
            ON lab_qc_results(method_code, measured_on, code);
        """,
    ),
)
