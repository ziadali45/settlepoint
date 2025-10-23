"""Schema migrations 97-98: whole-effluent toxicity testing.

Version 97 adds the per-plant test programme register and the
tests run under it; version 98 adds the dilution-series rows each
test is judged from and the repeat/retest workflow that follows
an invalid or exceeding test.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        97,
        """
        CREATE TABLE toxicity_programmes (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            species TEXT NOT NULL,
            test_kind TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            interval_days INTEGER NOT NULL CHECK (interval_days > 0),
            tu_limit REAL NOT NULL CHECK (tu_limit > 0),
            control_min_survival_pct REAL NOT NULL
                CHECK (control_min_survival_pct > 0
                    AND control_min_survival_pct <= 100),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_toxicity_programmes_plant
            ON toxicity_programmes(plant_code, status, test_kind);
        CREATE TABLE toxicity_tests (
            code TEXT PRIMARY KEY,
            programme_code TEXT NOT NULL
                REFERENCES toxicity_programmes(code),
            sampled_on TEXT NOT NULL,
            started_on TEXT NOT NULL,
            laboratory TEXT NOT NULL,
            control_survival_pct REAL NOT NULL
                CHECK (control_survival_pct >= 0
                    AND control_survival_pct <= 100),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            dissolved_oxygen_mg_l REAL NOT NULL
                CHECK (dissolved_oxygen_mg_l >= 0),
            ph REAL NOT NULL CHECK (ph >= 0 AND ph <= 14),
            status TEXT NOT NULL DEFAULT 'recorded',
            void_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (started_on >= sampled_on),
            CHECK ((status = 'voided') = (void_reason <> ''))
        );
        CREATE INDEX idx_toxicity_tests_programme
            ON toxicity_tests(programme_code, status, sampled_on, code);
        CREATE INDEX idx_toxicity_tests_day
            ON toxicity_tests(sampled_on, programme_code);
        """,
    ),
    (
        98,
        """
        CREATE TABLE toxicity_dilutions (
            test_code TEXT NOT NULL REFERENCES toxicity_tests(code),
            effluent_pct REAL NOT NULL
                CHECK (effluent_pct >= 0 AND effluent_pct <= 100),
            replicates INTEGER NOT NULL CHECK (replicates > 0),
            mean_response REAL NOT NULL CHECK (mean_response >= 0),
            sd_response REAL NOT NULL CHECK (sd_response >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (test_code, effluent_pct)
        );
        CREATE INDEX idx_toxicity_dilutions_test
            ON toxicity_dilutions(test_code, effluent_pct);
        CREATE TABLE toxicity_retests (
            code TEXT PRIMARY KEY,
            test_code TEXT NOT NULL REFERENCES toxicity_tests(code),
            requested_on TEXT NOT NULL,
            reason TEXT NOT NULL,
            owner TEXT NOT NULL,
            due_on TEXT,
            status TEXT NOT NULL DEFAULT 'open',
            replacement_test_code TEXT REFERENCES toxicity_tests(code),
            completed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK ((status = 'complete') = (completed_on IS NOT NULL)),
            CHECK (status <> 'complete'
                OR replacement_test_code IS NOT NULL),
            CHECK (due_on IS NULL OR due_on >= requested_on),
            CHECK (completed_on IS NULL OR completed_on >= requested_on)
        );
        CREATE INDEX idx_toxicity_retests_test
            ON toxicity_retests(test_code, status, requested_on);
        CREATE INDEX idx_toxicity_retests_status
            ON toxicity_retests(status, due_on, code);
        """,
    ),
)
