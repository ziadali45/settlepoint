"""Schema migrations 63-64: dosing optimisation and permit forecasting."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        63,
        """
        CREATE TABLE dose_trials (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            parameter TEXT NOT NULL,
            trialled_on TEXT NOT NULL,
            dose_mg_l REAL NOT NULL CHECK (dose_mg_l >= 0),
            flow_m3d REAL NOT NULL CHECK (flow_m3d > 0),
            influent_mg_l REAL NOT NULL CHECK (influent_mg_l > 0),
            effluent_mg_l REAL NOT NULL CHECK (effluent_mg_l >= 0),
            temperature_c REAL NOT NULL
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_dose_trials_series
            ON dose_trials(plant_code, chemical_code, parameter, trialled_on);
        """,
    ),
    (
        64,
        """
        CREATE TABLE permit_forecast_snapshots (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            as_of TEXT NOT NULL,
            lookback_days INTEGER NOT NULL CHECK (lookback_days > 0),
            horizon_days INTEGER NOT NULL CHECK (horizon_days > 0),
            load_reduction_pct REAL NOT NULL DEFAULT 0
                CHECK (load_reduction_pct >= 0 AND load_reduction_pct <= 90),
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            projected_value REAL,
            slope_per_day REAL,
            headroom_pct REAL,
            breach_date TEXT,
            risk_band TEXT NOT NULL,
            results_used INTEGER NOT NULL CHECK (results_used >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permit_forecast_snapshots_permit
            ON permit_forecast_snapshots(permit_code, parameter, as_of);
        """,
    ),
)
