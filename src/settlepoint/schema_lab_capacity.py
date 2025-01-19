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
)
