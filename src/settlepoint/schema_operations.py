"""Operations schema migrations, versions 3-10: sludge, energy, trade
consents, sampling custody, asset financials, renewals, certifications,
manifests, tariffs, and actor roles.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        3,
        """
        CREATE TABLE sludge_batches (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            produced_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            dry_solids_pct REAL NOT NULL
                CHECK (dry_solids_pct > 0 AND dry_solids_pct <= 100),
            status TEXT NOT NULL DEFAULT 'stored',
            disposal_route TEXT,
            disposed_on TEXT,
            contractor TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_plant ON sludge_batches(plant_code, produced_on);
        CREATE INDEX idx_sludge_status ON sludge_batches(status);
        CREATE TABLE energy_meters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            tariff_millicents_per_unit INTEGER NOT NULL DEFAULT 0
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_energy_meters_plant ON energy_meters(plant_code);
        CREATE TABLE energy_readings (
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            reading_date TEXT NOT NULL,
            consumption REAL NOT NULL CHECK (consumption >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            PRIMARY KEY (meter_code, reading_date)
        );
        CREATE INDEX idx_energy_readings_date ON energy_readings(reading_date);
        """,
    ),
    (
        4,
        """
        CREATE TABLE trade_consents (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            max_daily_flow_m3 REAL NOT NULL CHECK (max_daily_flow_m3 > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_consents_customer ON trade_consents(customer_code);
        CREATE INDEX idx_consents_plant ON trade_consents(plant_code, status);
        CREATE TABLE consent_limits (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, parameter)
        );
        CREATE TABLE consent_discharges (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            discharge_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            PRIMARY KEY (consent_code, discharge_date)
        );
        CREATE INDEX idx_discharges_date ON consent_discharges(discharge_date);
        CREATE TABLE consent_results (
            consent_code TEXT NOT NULL,
            discharge_date TEXT NOT NULL,
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, discharge_date, parameter),
            FOREIGN KEY (consent_code, discharge_date)
                REFERENCES consent_discharges(consent_code, discharge_date)
        );
        """,
    ),
    (
        5,
        """
        CREATE TABLE sampling_schedules (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            point TEXT NOT NULL,
            parameter TEXT NOT NULL,
            frequency_days INTEGER NOT NULL CHECK (frequency_days > 0),
            starts_on TEXT NOT NULL,
            next_due_on TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_schedules_plant ON sampling_schedules(plant_code, active);
        CREATE INDEX idx_schedules_due ON sampling_schedules(next_due_on);
        CREATE TABLE custody_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sample_code TEXT NOT NULL REFERENCES samples(code),
            handed_from TEXT NOT NULL,
            handed_to TEXT NOT NULL,
            handed_at TEXT NOT NULL,
            condition TEXT NOT NULL DEFAULT 'sealed',
            seal_code TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_custody_sample ON custody_events(sample_code, handed_at);
        """,
    ),
    (
        6,
        """
        ALTER TABLE assets ADD COLUMN purchase_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (purchase_cost_cents >= 0);
        ALTER TABLE assets ADD COLUMN residual_value_cents INTEGER NOT NULL DEFAULT 0
            CHECK (residual_value_cents >= 0);
        ALTER TABLE assets ADD COLUMN useful_life_years REAL
            CHECK (useful_life_years IS NULL OR useful_life_years > 0);
        ALTER TABLE assets ADD COLUMN replacement_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (replacement_cost_cents >= 0);
        """,
    ),
    (
        7,
        """
        CREATE TABLE permit_renewals (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            status TEXT NOT NULL DEFAULT 'draft',
            submitted_on TEXT,
            requested_expires_on TEXT NOT NULL,
            decision_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_renewals_permit ON permit_renewals(permit_code, status);
        CREATE TABLE operator_certifications (
            code TEXT PRIMARY KEY,
            operator_code TEXT NOT NULL REFERENCES operators(code),
            kind TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_certs_operator ON operator_certifications(operator_code);
        CREATE INDEX idx_certs_expiry ON operator_certifications(expires_on);
        """,
    ),
    (
        8,
        """
        CREATE TABLE sludge_manifests (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            carrier TEXT NOT NULL,
            vehicle TEXT NOT NULL DEFAULT '',
            destination TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'prepared',
            departed_at TEXT,
            arrived_at TEXT,
            received_wet_tonnes REAL
                CHECK (received_wet_tonnes IS NULL OR received_wet_tonnes >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_manifests_batch ON sludge_manifests(batch_code, status);
        """,
    ),
    (
        9,
        """
        CREATE TABLE energy_tariff_periods (
            code TEXT PRIMARY KEY,
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            starts_on TEXT NOT NULL,
            ends_on TEXT,
            tariff_millicents_per_unit INTEGER NOT NULL
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL,
            CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX idx_tariffs_meter ON energy_tariff_periods(meter_code, starts_on);
        """,
    ),
    (
        10,
        """
        CREATE TABLE actor_roles (
            actor TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
)
