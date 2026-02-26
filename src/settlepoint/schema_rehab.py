"""Schema migrations 101-102: sewer rehabilitation prioritisation.

Migration 101 holds the prioritisation evidence: candidate
assessments snapshot the four scoring inputs per pipe, and
programmes carry the budget envelope a generation run spends
against. Migration 102 holds delivery: schemes with their
method-selection options, post-rehab verifications and measured
benefit records. Scores are stored, not recomputed on read, so a
programme decision stays auditable against the evidence and
weights in force when it was taken.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        101,
        """
        CREATE TABLE rehab_candidates (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            assessed_on TEXT NOT NULL,
            condition_grade INTEGER
                CHECK (condition_grade IS NULL
                    OR condition_grade BETWEEN 1 AND 5),
            condition_source TEXT NOT NULL DEFAULT 'none',
            criticality INTEGER NOT NULL CHECK (criticality BETWEEN 1 AND 5),
            consequence INTEGER NOT NULL CHECK (consequence BETWEEN 1 AND 5),
            hydraulic_deficiency_pct REAL NOT NULL
                CHECK (hydraulic_deficiency_pct >= 0
                    AND hydraulic_deficiency_pct <= 100),
            infiltration_l_s REAL
                CHECK (infiltration_l_s IS NULL OR infiltration_l_s >= 0),
            score REAL NOT NULL CHECK (score >= 0 AND score <= 100),
            band TEXT NOT NULL,
            recommended_method TEXT NOT NULL,
            estimated_cost_cents INTEGER NOT NULL
                CHECK (estimated_cost_cents >= 0),
            basis TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_rehab_candidates_pipe
            ON rehab_candidates(pipe_code, assessed_on, code);
        CREATE INDEX idx_rehab_candidates_score
            ON rehab_candidates(band, score);
        CREATE TABLE rehab_programmes (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            name TEXT NOT NULL,
            budget_year INTEGER NOT NULL
                CHECK (budget_year >= 2000 AND budget_year <= 2100),
            budget_cents INTEGER NOT NULL CHECK (budget_cents >= 0),
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            min_score REAL NOT NULL DEFAULT 30
                CHECK (min_score >= 0 AND min_score <= 100),
            status TEXT NOT NULL DEFAULT 'draft',
            generated_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (ends_on >= starts_on)
        );
        CREATE INDEX idx_rehab_programmes_catchment
            ON rehab_programmes(catchment_code, status, budget_year);
        """,
    ),
)
