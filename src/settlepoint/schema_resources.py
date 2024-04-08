"""Resources schema migrations, versions 20-28: purchasing, corrective
actions, budgets, sensors, tankers, odour complaints, pump runs,
landbank fields, and laboratory QA checks.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        20,
        """
        CREATE TABLE purchase_orders (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            supplier TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            ordered_on TEXT,
            expected_on TEXT,
            received_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE purchase_order_lines (
            order_code TEXT NOT NULL REFERENCES purchase_orders(code),
            line_no INTEGER NOT NULL,
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL CHECK (quantity > 0),
            unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
            received_quantity REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (order_code, line_no)
        );
        """,
    ),
    (
        21,
        """
        CREATE TABLE corrective_actions (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            incident_code TEXT REFERENCES incidents(code),
            title TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT '',
            due_on TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            completed_on TEXT,
            evidence TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_actions_plant ON corrective_actions(plant_code, status);
        """,
    ),
    (
        22,
        """
        CREATE TABLE budgets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            category TEXT NOT NULL,
            period TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            created_at TEXT NOT NULL,
            UNIQUE (plant_code, category, period)
        );
        CREATE TABLE budget_actuals (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            category TEXT NOT NULL,
            spent_on TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_actuals_plant
            ON budget_actuals(plant_code, category, spent_on);
        """,
    ),
    (
        23,
        """
        CREATE TABLE sensors (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            parameter TEXT NOT NULL,
            unit TEXT NOT NULL,
            low_threshold REAL,
            high_threshold REAL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE sensor_readings (
            sensor_code TEXT NOT NULL REFERENCES sensors(code),
            recorded_at TEXT NOT NULL,
            value REAL NOT NULL,
            quality TEXT NOT NULL DEFAULT 'good',
            PRIMARY KEY (sensor_code, recorded_at)
        );
        CREATE INDEX idx_readings_sensor ON sensor_readings(sensor_code, recorded_at);
        """,
    ),
    (
        24,
        """
        CREATE TABLE tankers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            capacity_m3 REAL NOT NULL CHECK (capacity_m3 > 0),
            compartment_count INTEGER NOT NULL DEFAULT 1
                CHECK (compartment_count BETWEEN 1 AND 8),
            status TEXT NOT NULL DEFAULT 'available',
            home_plant_code TEXT REFERENCES plants(code),
            created_at TEXT NOT NULL
        );
        CREATE TABLE tanker_jobs (
            code TEXT PRIMARY KEY,
            tanker_code TEXT NOT NULL REFERENCES tankers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            kind TEXT NOT NULL,
            scheduled_on TEXT NOT NULL,
            window_start TEXT NOT NULL DEFAULT '08:00',
            window_end TEXT NOT NULL DEFAULT '16:00',
            volume_m3 REAL NOT NULL CHECK (volume_m3 > 0),
            actual_volume_m3 REAL CHECK (actual_volume_m3 IS NULL OR actual_volume_m3 >= 0),
            sludge_batch_code TEXT REFERENCES sludge_batches(code),
            chemical_code TEXT REFERENCES chemicals(code),
            destination TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'planned',
            completed_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (window_end > window_start)
        );
        CREATE INDEX idx_tanker_jobs_day ON tanker_jobs(tanker_code, scheduled_on, status);
        CREATE INDEX idx_tanker_jobs_plant ON tanker_jobs(plant_code, scheduled_on);
        """,
    ),
)
