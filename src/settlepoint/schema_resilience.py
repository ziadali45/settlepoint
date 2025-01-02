"""Schema migrations 83-84: asset resilience, sewer CCTV defect coding."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        83,
        """
        CREATE TABLE resilience_assessments (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            assessed_on TEXT NOT NULL,
            consequence INTEGER NOT NULL CHECK (consequence BETWEEN 1 AND 5),
            likelihood INTEGER NOT NULL CHECK (likelihood BETWEEN 1 AND 5),
            risk_score INTEGER NOT NULL CHECK (risk_score BETWEEN 1 AND 25),
            risk_band TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'current',
            basis TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_resilience_assessments_plant
            ON resilience_assessments(plant_code, status, assessed_on);
        CREATE INDEX idx_resilience_assessments_asset
            ON resilience_assessments(asset_code, status, assessed_on);
        CREATE TABLE climate_exposures (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            hazard TEXT NOT NULL,
            scenario TEXT NOT NULL,
            exposure_level INTEGER NOT NULL
                CHECK (exposure_level BETWEEN 1 AND 5),
            assessed_on TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_climate_exposures_scope
            ON climate_exposures(
                plant_code, COALESCE(asset_code, ''), hazard, scenario);
        CREATE INDEX idx_climate_exposures_plant
            ON climate_exposures(plant_code, hazard, exposure_level);
        CREATE TABLE adaptation_options (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            assessment_code TEXT NOT NULL
                REFERENCES resilience_assessments(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            risk_reduction_pct REAL NOT NULL
                CHECK (risk_reduction_pct >= 0 AND risk_reduction_pct <= 100),
            status TEXT NOT NULL DEFAULT 'proposed',
            implemented_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (implemented_on IS NULL OR status = 'implemented')
        );
        CREATE INDEX idx_adaptation_options_plant
            ON adaptation_options(plant_code, status);
        CREATE INDEX idx_adaptation_options_assessment
            ON adaptation_options(assessment_code, status);
        CREATE TABLE resilience_plans (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            horizon_year INTEGER NOT NULL
                CHECK (horizon_year BETWEEN 2000 AND 2200),
            budget_cents INTEGER NOT NULL DEFAULT 0 CHECK (budget_cents >= 0),
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_resilience_plans_plant
            ON resilience_plans(plant_code, status, horizon_year);
        CREATE TABLE resilience_plan_actions (
            code TEXT PRIMARY KEY,
            plan_code TEXT NOT NULL REFERENCES resilience_plans(code),
            option_code TEXT REFERENCES adaptation_options(code),
            title TEXT NOT NULL,
            priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 5),
            due_on TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            status TEXT NOT NULL DEFAULT 'pending',
            completed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK (completed_on IS NULL OR status = 'done')
        );
        CREATE INDEX idx_resilience_actions_plan
            ON resilience_plan_actions(plan_code, status, priority, due_on);
        """,
    ),
    (
        84,
        """
        CREATE TABLE cctv_surveys (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            surveyed_on TEXT NOT NULL,
            direction TEXT NOT NULL DEFAULT 'downstream',
            surveyed_length_m REAL NOT NULL CHECK (surveyed_length_m > 0),
            crew TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'complete',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_cctv_surveys_pipe
            ON cctv_surveys(pipe_code, surveyed_on);
        CREATE INDEX idx_cctv_surveys_date
            ON cctv_surveys(surveyed_on, status);
        CREATE TABLE cctv_defects (
            code TEXT PRIMARY KEY,
            survey_code TEXT NOT NULL REFERENCES cctv_surveys(code),
            defect_code TEXT NOT NULL,
            category TEXT NOT NULL,
            severity INTEGER NOT NULL CHECK (severity BETWEEN 1 AND 5),
            chainage_m REAL NOT NULL CHECK (chainage_m >= 0),
            clock_position INTEGER
                CHECK (clock_position IS NULL
                    OR clock_position BETWEEN 1 AND 12),
            extent_pct REAL CHECK (extent_pct IS NULL
                OR (extent_pct >= 0 AND extent_pct <= 100)),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_cctv_defects_survey
            ON cctv_defects(survey_code, category, severity);
        CREATE INDEX idx_cctv_defects_code
            ON cctv_defects(defect_code, severity);
        """,
    ),
)
