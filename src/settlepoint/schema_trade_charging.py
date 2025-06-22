"""Schema migrations 87-88: trade-effluent charging depth.

87 adds strength sampling campaigns and the samples taken under
them; 88 adds charge adjustment notes and estimated-versus-actual
reconciliations against persisted charges.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        87,
        """
        CREATE TABLE charge_sampling_campaigns (
            code TEXT PRIMARY KEY,
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            planned_samples INTEGER NOT NULL CHECK (planned_samples > 0),
            sample_kind TEXT NOT NULL DEFAULT 'composite',
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL,
            UNIQUE (consent_code, period_start, period_end, sample_kind),
            CHECK (period_end >= period_start)
        );
        CREATE INDEX idx_charge_campaigns_consent
            ON charge_sampling_campaigns(consent_code, period_start, status);
        CREATE TABLE charge_strength_samples (
            code TEXT PRIMARY KEY,
            campaign_code TEXT NOT NULL
                REFERENCES charge_sampling_campaigns(code),
            sampled_on TEXT NOT NULL,
            aliquots INTEGER NOT NULL DEFAULT 1 CHECK (aliquots > 0),
            composite_hours REAL NOT NULL DEFAULT 0
                CHECK (composite_hours >= 0 AND composite_hours <= 168),
            bod_mg_l REAL CHECK (bod_mg_l IS NULL OR bod_mg_l >= 0),
            ss_mg_l REAL CHECK (ss_mg_l IS NULL OR ss_mg_l >= 0),
            status TEXT NOT NULL DEFAULT 'taken',
            created_at TEXT NOT NULL,
            CHECK (bod_mg_l IS NOT NULL OR ss_mg_l IS NOT NULL)
        );
        CREATE INDEX idx_charge_samples_campaign
            ON charge_strength_samples(campaign_code, sampled_on, status);
        """,
    ),
    (
        88,
        """
        CREATE TABLE charge_adjustments (
            code TEXT PRIMARY KEY,
            charge_code TEXT NOT NULL REFERENCES consent_charges(code),
            kind TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            status TEXT NOT NULL DEFAULT 'draft',
            requested_by TEXT NOT NULL,
            decided_by TEXT,
            created_at TEXT NOT NULL,
            decided_at TEXT,
            applied_on TEXT
        );
        CREATE INDEX idx_charge_adjustments_charge
            ON charge_adjustments(charge_code, status, kind);
        CREATE TABLE charge_reconciliations (
            code TEXT PRIMARY KEY,
            charge_code TEXT NOT NULL REFERENCES consent_charges(code),
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            estimated_volume_m3 REAL NOT NULL CHECK (estimated_volume_m3 >= 0),
            actual_volume_m3 REAL NOT NULL CHECK (actual_volume_m3 >= 0),
            estimated_bod_kg REAL NOT NULL CHECK (estimated_bod_kg >= 0),
            actual_bod_kg REAL NOT NULL CHECK (actual_bod_kg >= 0),
            estimated_ss_kg REAL NOT NULL CHECK (estimated_ss_kg >= 0),
            actual_ss_kg REAL NOT NULL CHECK (actual_ss_kg >= 0),
            estimated_cents INTEGER NOT NULL CHECK (estimated_cents >= 0),
            actual_cents INTEGER NOT NULL CHECK (actual_cents >= 0),
            variance_cents INTEGER NOT NULL,
            actual_partial INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL,
            UNIQUE (charge_code),
            CHECK (period_end >= period_start)
        );
        CREATE INDEX idx_charge_reconciliations_consent
            ON charge_reconciliations(consent_code, period_start, status);
        """,
    ),
)
