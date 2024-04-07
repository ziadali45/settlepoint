"""Control schema migrations, versions 11-19: dosing targets, storm
events, consent charging, SPC baselines, work-order costing, invoice
payments, alarms, condition assessments, and shift handovers.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        11,
        """
        CREATE TABLE dosing_targets (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            target_mg_per_l REAL NOT NULL CHECK (target_mg_per_l > 0),
            tolerance_pct REAL NOT NULL CHECK (tolerance_pct >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, chemical_code)
        );
        """,
    ),
    (
        12,
        """
        CREATE TABLE storm_events (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            rainfall_mm REAL NOT NULL DEFAULT 0 CHECK (rainfall_mm >= 0),
            peak_flow_m3d REAL CHECK (peak_flow_m3d IS NULL OR peak_flow_m3d >= 0),
            status TEXT NOT NULL DEFAULT 'forecast',
            created_at TEXT NOT NULL,
            CHECK (ended_at IS NULL OR ended_at > started_at)
        );
        CREATE INDEX idx_storms_plant ON storm_events(plant_code, started_at);
        CREATE INDEX idx_storms_status ON storm_events(status);
        """,
    ),
    (
        13,
        """
        CREATE TABLE consent_tariffs (
            consent_code TEXT PRIMARY KEY REFERENCES trade_consents(code),
            fixed_cents INTEGER NOT NULL DEFAULT 0 CHECK (fixed_cents >= 0),
            reception_cents_per_m3 INTEGER NOT NULL DEFAULT 0
                CHECK (reception_cents_per_m3 >= 0),
            volume_cents_per_m3 INTEGER NOT NULL DEFAULT 0
                CHECK (volume_cents_per_m3 >= 0),
            bod_cents_per_kg INTEGER NOT NULL DEFAULT 0 CHECK (bod_cents_per_kg >= 0),
            ss_cents_per_kg INTEGER NOT NULL DEFAULT 0 CHECK (ss_cents_per_kg >= 0),
            reference_bod_mg_l REAL NOT NULL DEFAULT 300 CHECK (reference_bod_mg_l > 0),
            reference_ss_mg_l REAL NOT NULL DEFAULT 400 CHECK (reference_ss_mg_l > 0),
            exceedance_surcharge_pct REAL NOT NULL DEFAULT 0
                CHECK (exceedance_surcharge_pct >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE consent_charges (
            code TEXT PRIMARY KEY,
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            volume_m3 REAL NOT NULL CHECK (volume_m3 >= 0),
            bod_kg REAL NOT NULL CHECK (bod_kg >= 0),
            ss_kg REAL NOT NULL CHECK (ss_kg >= 0),
            fixed_cents INTEGER NOT NULL CHECK (fixed_cents >= 0),
            variable_cents INTEGER NOT NULL CHECK (variable_cents >= 0),
            surcharge_cents INTEGER NOT NULL DEFAULT 0 CHECK (surcharge_cents >= 0),
            total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
            status TEXT NOT NULL DEFAULT 'draft',
            invoice_code TEXT REFERENCES invoices(code),
            created_at TEXT NOT NULL,
            UNIQUE (consent_code, period_start, period_end),
            CHECK (period_end >= period_start)
        );
        CREATE INDEX idx_charges_consent ON consent_charges(consent_code, period_start);
        """,
    ),
    (
        14,
        """
        CREATE TABLE spc_baselines (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            point TEXT NOT NULL,
            parameter TEXT NOT NULL,
            mean_value REAL NOT NULL,
            stddev_value REAL NOT NULL CHECK (stddev_value >= 0),
            sample_count INTEGER NOT NULL CHECK (sample_count > 0),
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            set_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, point, parameter),
            CHECK (window_end >= window_start)
        );
        """,
    ),
    (
        15,
        """
        ALTER TABLE work_orders ADD COLUMN estimate_cents INTEGER NOT NULL DEFAULT 0
            CHECK (estimate_cents >= 0);
        CREATE TABLE work_order_labour (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_code TEXT NOT NULL REFERENCES work_orders(code),
            operator_code TEXT REFERENCES operators(code),
            worked_on TEXT NOT NULL,
            hours REAL NOT NULL CHECK (hours > 0),
            rate_cents_per_hour INTEGER NOT NULL CHECK (rate_cents_per_hour >= 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_wo_labour_order ON work_order_labour(work_order_code);
        CREATE TABLE work_order_parts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_code TEXT NOT NULL REFERENCES work_orders(code),
            description TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity > 0),
            unit_cost_cents INTEGER NOT NULL CHECK (unit_cost_cents >= 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            supplier TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_wo_parts_order ON work_order_parts(work_order_code);
        """,
    ),
)
