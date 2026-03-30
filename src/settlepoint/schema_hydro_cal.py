"""Schema migrations 105-106: network hydraulic model calibration.

Version 105 adds the model register (one versioned hydraulic model
per catchment build), its calibration and verification events, and
the observed-versus-modelled points each event is judged from.
Version 106 adds parameter adjustment records (roughness,
infiltration, runoff coefficient, with before/after values) and
recalibration tasks that track when a model must be confronted
with fresh field evidence again.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        105,
        """
        CREATE TABLE hydro_cal_models (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            name TEXT NOT NULL,
            version_label TEXT NOT NULL,
            software TEXT NOT NULL,
            roughness_basis TEXT NOT NULL,
            base_roughness_n REAL NOT NULL
                CHECK (base_roughness_n > 0 AND base_roughness_n <= 0.1),
            infiltration_mm_day REAL NOT NULL
                CHECK (infiltration_mm_day >= 0 AND infiltration_mm_day <= 100),
            runoff_coefficient REAL NOT NULL
                CHECK (runoff_coefficient > 0 AND runoff_coefficient <= 1),
            recal_interval_days INTEGER NOT NULL
                CHECK (recal_interval_days > 0),
            built_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL,
            UNIQUE (catchment_code, version_label)
        );
        CREATE INDEX idx_hydro_cal_models_catchment
            ON hydro_cal_models(catchment_code, status, built_on, code);
        CREATE TABLE hydro_cal_events (
            code TEXT PRIMARY KEY,
            model_code TEXT NOT NULL REFERENCES hydro_cal_models(code),
            kind TEXT NOT NULL,
            monitor_code TEXT NOT NULL,
            monitor_kind TEXT NOT NULL,
            started_on TEXT NOT NULL,
            ended_on TEXT NOT NULL,
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            antecedent_dry_days INTEGER NOT NULL
                CHECK (antecedent_dry_days >= 0),
            status TEXT NOT NULL DEFAULT 'recorded',
            void_reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (ended_on >= started_on),
            CHECK ((status = 'voided') = (void_reason <> ''))
        );
        CREATE INDEX idx_hydro_cal_events_model
            ON hydro_cal_events(model_code, kind, status, started_on, code);
        CREATE INDEX idx_hydro_cal_events_monitor
            ON hydro_cal_events(monitor_code, started_on, code);
        CREATE TABLE hydro_cal_points (
            event_code TEXT NOT NULL REFERENCES hydro_cal_events(code),
            observed_at TEXT NOT NULL,
            observed_flow_l_s REAL NOT NULL CHECK (observed_flow_l_s >= 0),
            modelled_flow_l_s REAL NOT NULL CHECK (modelled_flow_l_s >= 0),
            observed_depth_m REAL CHECK (observed_depth_m >= 0),
            modelled_depth_m REAL CHECK (modelled_depth_m >= 0),
            quality TEXT NOT NULL DEFAULT 'good',
            created_at TEXT NOT NULL,
            PRIMARY KEY (event_code, observed_at),
            CHECK ((observed_depth_m IS NULL) = (modelled_depth_m IS NULL))
        );
        CREATE INDEX idx_hydro_cal_points_event
            ON hydro_cal_points(event_code, quality, observed_at);
        """,
    ),
    (
        106,
        """
        CREATE TABLE hydro_cal_adjustments (
            code TEXT PRIMARY KEY,
            model_code TEXT NOT NULL REFERENCES hydro_cal_models(code),
            event_code TEXT REFERENCES hydro_cal_events(code),
            parameter TEXT NOT NULL,
            scope TEXT NOT NULL,
            scope_ref TEXT NOT NULL DEFAULT '',
            before_value REAL NOT NULL,
            after_value REAL NOT NULL,
            reason TEXT NOT NULL,
            effective_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'proposed',
            created_at TEXT NOT NULL,
            CHECK (before_value <> after_value),
            CHECK ((scope = 'catchment') = (scope_ref = ''))
        );
        CREATE INDEX idx_hydro_cal_adjustments_model
            ON hydro_cal_adjustments(model_code, status, effective_on, code);
        CREATE INDEX idx_hydro_cal_adjustments_event
            ON hydro_cal_adjustments(event_code, parameter);
        CREATE TABLE hydro_cal_recalibrations (
            code TEXT PRIMARY KEY,
            model_code TEXT NOT NULL REFERENCES hydro_cal_models(code),
            due_on TEXT NOT NULL,
            reason TEXT NOT NULL,
            owner TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            completion_event_code TEXT REFERENCES hydro_cal_events(code),
            completed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK ((status = 'complete') = (completed_on IS NOT NULL)),
            CHECK (status <> 'complete'
                OR completion_event_code IS NOT NULL)
        );
        CREATE INDEX idx_hydro_cal_recalibrations_model
            ON hydro_cal_recalibrations(model_code, status, due_on, code);
        CREATE INDEX idx_hydro_cal_recalibrations_status
            ON hydro_cal_recalibrations(status, due_on, code);
        """,
    ),
)
