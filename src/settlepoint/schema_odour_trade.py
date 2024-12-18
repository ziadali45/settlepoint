"""Schema migrations: odour dispersion modelling, trade-effluent risk."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        79,
        """
        CREATE TABLE odour_sources (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            emission_rate_ou_s REAL NOT NULL CHECK (emission_rate_ou_s > 0),
            h2s_mg_s REAL NOT NULL DEFAULT 0 CHECK (h2s_mg_s >= 0),
            stack_height_m REAL NOT NULL DEFAULT 0 CHECK (stack_height_m >= 0),
            area_m2 REAL NOT NULL CHECK (area_m2 > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_sources_plant
            ON odour_sources(plant_code, status, source_kind);
        CREATE TABLE odour_receptors (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            receptor_kind TEXT NOT NULL,
            distance_m REAL NOT NULL CHECK (distance_m > 0),
            bearing_deg REAL NOT NULL CHECK (bearing_deg >= 0 AND bearing_deg < 360),
            threshold_ou_m3 REAL NOT NULL CHECK (threshold_ou_m3 > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_receptors_plant
            ON odour_receptors(plant_code, status, receptor_kind);
        CREATE TABLE odour_scenarios (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            wind_speed_m_s REAL NOT NULL CHECK (wind_speed_m_s > 0),
            wind_from_deg REAL NOT NULL
                CHECK (wind_from_deg >= 0 AND wind_from_deg < 360),
            stability_class TEXT NOT NULL,
            frequency_pct REAL NOT NULL
                CHECK (frequency_pct >= 0 AND frequency_pct <= 100),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_scenarios_plant
            ON odour_scenarios(plant_code, status, stability_class);
        CREATE TABLE odour_dispersion_runs (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            source_code TEXT NOT NULL REFERENCES odour_sources(code),
            receptor_code TEXT NOT NULL REFERENCES odour_receptors(code),
            scenario_code TEXT NOT NULL REFERENCES odour_scenarios(code),
            run_on TEXT NOT NULL,
            sigma_y_m REAL NOT NULL CHECK (sigma_y_m > 0),
            sigma_z_m REAL NOT NULL CHECK (sigma_z_m > 0),
            alignment REAL NOT NULL CHECK (alignment >= 0 AND alignment <= 1),
            predicted_ou_m3 REAL NOT NULL CHECK (predicted_ou_m3 >= 0),
            predicted_h2s_ug_m3 REAL NOT NULL CHECK (predicted_h2s_ug_m3 >= 0),
            threshold_ou_m3 REAL NOT NULL CHECK (threshold_ou_m3 > 0),
            frequency_pct REAL NOT NULL
                CHECK (frequency_pct >= 0 AND frequency_pct <= 100),
            odour_hours_pct REAL NOT NULL CHECK (odour_hours_pct >= 0),
            exceeds_threshold INTEGER NOT NULL CHECK (exceeds_threshold IN (0, 1)),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_runs_plant
            ON odour_dispersion_runs(plant_code, run_on, exceeds_threshold);
        CREATE INDEX idx_odour_runs_receptor
            ON odour_dispersion_runs(receptor_code, run_on);
        CREATE TABLE odour_mitigations (
            code TEXT PRIMARY KEY,
            source_code TEXT NOT NULL REFERENCES odour_sources(code),
            kind TEXT NOT NULL,
            efficiency_pct REAL NOT NULL
                CHECK (efficiency_pct >= 0 AND efficiency_pct <= 100),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            installed_on TEXT,
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_odour_mitigations_source
            ON odour_mitigations(source_code, status, kind);
        """,
    ),
)
