"""Database schema migrations, append-only and contiguity-checked.

Each entry is ``(version, sql)``; ``store`` applies missing versions in
order, each inside its own transaction. Never edit a shipped migration:
add the next version instead, so existing databases upgrade cleanly.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE plants (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE process_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_m3d REAL NOT NULL CHECK (capacity_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_units_plant ON process_units(plant_code);
        CREATE TABLE assets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            criticality TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'operational',
            installed_on TEXT,
            next_service_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_assets_plant ON assets(plant_code);
        CREATE INDEX idx_assets_service ON assets(next_service_on);
        CREATE TABLE permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            authority TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permits_plant ON permits(plant_code);
        CREATE TABLE permit_limits (
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            PRIMARY KEY (permit_code, parameter, averaging)
        );
        CREATE TABLE samples (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            point TEXT NOT NULL,
            sampled_at TEXT NOT NULL,
            sampler TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_samples_plant_time ON samples(plant_code, sampled_at);
        CREATE TABLE lab_results (
            sample_code TEXT NOT NULL REFERENCES samples(code),
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (sample_code, parameter)
        );
        CREATE TABLE chemicals (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            unit TEXT NOT NULL,
            reorder_level REAL NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
            unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE TABLE chemical_stock (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            PRIMARY KEY (plant_code, chemical_code)
        );
        CREATE TABLE chemical_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plant_code TEXT NOT NULL,
            chemical_code TEXT NOT NULL,
            delta REAL NOT NULL,
            reason TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_movements_plant ON chemical_movements(plant_code, chemical_code);
        CREATE TABLE work_orders (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            title TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            due_on TEXT,
            assignee TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX idx_work_orders_status ON work_orders(status, due_on);
        CREATE TABLE incidents (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            title TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'minor',
            status TEXT NOT NULL DEFAULT 'open',
            description TEXT NOT NULL DEFAULT '',
            resolution TEXT NOT NULL DEFAULT '',
            opened_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE INDEX idx_incidents_plant ON incidents(plant_code, status);
        CREATE TABLE operators (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            licence_level TEXT NOT NULL DEFAULT 'operator',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE shifts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            operator_code TEXT NOT NULL REFERENCES operators(code),
            role TEXT NOT NULL DEFAULT 'operator',
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_shifts_operator ON shifts(operator_code, starts_at);
        CREATE INDEX idx_shifts_plant ON shifts(plant_code, starts_at);
        CREATE TABLE flow_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            reading_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            rainfall_mm REAL NOT NULL DEFAULT 0 CHECK (rainfall_mm >= 0),
            PRIMARY KEY (plant_code, reading_date)
        );
        CREATE TABLE customers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE invoices (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            total_cents INTEGER NOT NULL DEFAULT 0 CHECK (total_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_invoices_customer ON invoices(customer_code, status);
        CREATE TABLE invoice_lines (
            invoice_code TEXT NOT NULL REFERENCES invoices(code),
            line_no INTEGER NOT NULL,
            description TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity >= 0),
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            PRIMARY KEY (invoice_code, line_no)
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_code TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX idx_audit_entity ON audit_log(entity, entity_code);
        """,
    ),
)
