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
    (
        102,
        """
        CREATE TABLE rehab_schemes (
            code TEXT PRIMARY KEY,
            programme_code TEXT REFERENCES rehab_programmes(code),
            candidate_code TEXT NOT NULL REFERENCES rehab_candidates(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            method TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed',
            priority_score REAL NOT NULL
                CHECK (priority_score >= 0 AND priority_score <= 100),
            estimated_cost_cents INTEGER NOT NULL
                CHECK (estimated_cost_cents >= 0),
            actual_cost_cents INTEGER
                CHECK (actual_cost_cents IS NULL OR actual_cost_cents >= 0),
            planned_start_on TEXT,
            planned_end_on TEXT,
            delivered_on TEXT,
            verified_on TEXT,
            pre_condition_grade INTEGER
                CHECK (pre_condition_grade IS NULL
                    OR pre_condition_grade BETWEEN 1 AND 5),
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (planned_end_on IS NULL OR planned_start_on IS NULL
                OR planned_end_on >= planned_start_on),
            CHECK ((status = 'verified') = (verified_on IS NOT NULL))
        );
        CREATE INDEX idx_rehab_schemes_programme
            ON rehab_schemes(programme_code, status, priority_score);
        CREATE INDEX idx_rehab_schemes_pipe
            ON rehab_schemes(pipe_code, status);
        CREATE TABLE rehab_method_options (
            scheme_code TEXT NOT NULL REFERENCES rehab_schemes(code),
            method TEXT NOT NULL,
            estimated_cost_cents INTEGER NOT NULL
                CHECK (estimated_cost_cents >= 0),
            design_life_years INTEGER NOT NULL
                CHECK (design_life_years > 0),
            capacity_change_pct REAL NOT NULL DEFAULT 0,
            disruption INTEGER NOT NULL CHECK (disruption BETWEEN 1 AND 5),
            selected INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1)),
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            PRIMARY KEY (scheme_code, method)
        );
        CREATE TABLE rehab_verifications (
            code TEXT PRIMARY KEY,
            scheme_code TEXT NOT NULL REFERENCES rehab_schemes(code),
            verified_on TEXT NOT NULL,
            method TEXT NOT NULL,
            post_condition_grade INTEGER NOT NULL
                CHECK (post_condition_grade BETWEEN 1 AND 5),
            infiltration_l_s REAL
                CHECK (infiltration_l_s IS NULL OR infiltration_l_s >= 0),
            passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
            inspector TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_rehab_verifications_scheme
            ON rehab_verifications(scheme_code, verified_on, code);
        CREATE TABLE rehab_benefits (
            code TEXT PRIMARY KEY,
            scheme_code TEXT NOT NULL REFERENCES rehab_schemes(code),
            measured_on TEXT NOT NULL,
            infiltration_before_l_s REAL NOT NULL
                CHECK (infiltration_before_l_s >= 0),
            infiltration_after_l_s REAL NOT NULL
                CHECK (infiltration_after_l_s >= 0),
            collapses_avoided REAL NOT NULL CHECK (collapses_avoided >= 0),
            horizon_years REAL NOT NULL CHECK (horizon_years > 0),
            basis TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_rehab_benefits_scheme
            ON rehab_benefits(scheme_code, measured_on, code);
        """,
    ),
)
