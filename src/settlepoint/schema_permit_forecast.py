"""Schema migrations 103-104: permit-limit forecasting depth.

103 adds the consent limit-term register (determinand, limit kind,
percentile, averaging period, effective window and alert fraction)
and frozen percentile forecast runs against those terms. 104 adds
forecast-versus-actual verifications and threshold alerts raised
when a projected percentile approaches its limit.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        103,
        """
        CREATE TABLE permit_limit_terms (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            limit_kind TEXT NOT NULL DEFAULT 'percentile',
            percentile REAL,
            limit_value REAL NOT NULL CHECK (limit_value > 0),
            unit TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            window_days INTEGER NOT NULL DEFAULT 90
                CHECK (window_days BETWEEN 7 AND 730),
            alert_fraction REAL NOT NULL DEFAULT 0.85
                CHECK (alert_fraction > 0 AND alert_fraction <= 1),
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            status TEXT NOT NULL DEFAULT 'draft',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (effective_to IS NULL OR effective_to >= effective_from),
            CHECK (percentile IS NULL OR (percentile > 50 AND percentile < 100))
        );
        CREATE INDEX idx_permit_terms_permit
            ON permit_limit_terms(permit_code, parameter, status, effective_from);
        CREATE TABLE permit_percentile_runs (
            code TEXT PRIMARY KEY,
            term_code TEXT NOT NULL REFERENCES permit_limit_terms(code),
            as_of TEXT NOT NULL,
            horizon_days INTEGER NOT NULL CHECK (horizon_days BETWEEN 1 AND 730),
            lookback_days INTEGER NOT NULL CHECK (lookback_days BETWEEN 7 AND 1095),
            method TEXT NOT NULL DEFAULT 'log_trend_residual',
            assessment_percentile REAL NOT NULL,
            projected_value REAL,
            projected_median REAL,
            projected_percentile REAL,
            slope_log_per_day REAL,
            residual_log_sd REAL,
            headroom_pct REAL,
            projected_ratio REAL,
            breach_probability_pct REAL,
            risk_band TEXT NOT NULL DEFAULT 'unknown',
            basis TEXT NOT NULL DEFAULT '',
            results_used INTEGER NOT NULL DEFAULT 0 CHECK (results_used >= 0),
            results_excluded INTEGER NOT NULL DEFAULT 0 CHECK (results_excluded >= 0),
            rolling_percentile REAL,
            status TEXT NOT NULL DEFAULT 'issued',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permit_runs_term
            ON permit_percentile_runs(term_code, as_of, status);
        """,
    ),
    (
        104,
        """
        CREATE TABLE permit_run_verifications (
            code TEXT PRIMARY KEY,
            run_code TEXT NOT NULL UNIQUE REFERENCES permit_percentile_runs(code),
            term_code TEXT NOT NULL REFERENCES permit_limit_terms(code),
            verified_on TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            actual_percentile REAL,
            actual_median REAL,
            actual_max REAL,
            results_used INTEGER NOT NULL DEFAULT 0 CHECK (results_used >= 0),
            error_value REAL,
            pct_error REAL,
            within_20pct INTEGER,
            verdict TEXT NOT NULL DEFAULT 'insufficient_data',
            created_at TEXT NOT NULL,
            CHECK (window_end >= window_start)
        );
        CREATE INDEX idx_permit_verifications_term
            ON permit_run_verifications(term_code, verified_on, verdict);
        CREATE TABLE permit_forecast_alerts (
            code TEXT PRIMARY KEY,
            term_code TEXT NOT NULL REFERENCES permit_limit_terms(code),
            run_code TEXT REFERENCES permit_percentile_runs(code),
            raised_on TEXT NOT NULL,
            level TEXT NOT NULL DEFAULT 'watch',
            threshold_fraction REAL NOT NULL
                CHECK (threshold_fraction > 0 AND threshold_fraction <= 1),
            projected_ratio REAL NOT NULL CHECK (projected_ratio >= 0),
            status TEXT NOT NULL DEFAULT 'open',
            acknowledged_by TEXT,
            acknowledged_on TEXT,
            resolved_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permit_alerts_term
            ON permit_forecast_alerts(term_code, status, level, raised_on);
        """,
    ),
)
