"""Schema migrations 95-96: sediment management and DBP monitoring."""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        95,
        """
        CREATE TABLE sediment_campaigns (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            name TEXT NOT NULL,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            method TEXT NOT NULL,
            target_pipes INTEGER NOT NULL CHECK (target_pipes > 0),
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL,
            CHECK (ends_on >= starts_on)
        );
        CREATE INDEX idx_sediment_campaigns_catchment
            ON sediment_campaigns(catchment_code, status, starts_on);
        CREATE TABLE sediment_surveys (
            code TEXT PRIMARY KEY,
            campaign_code TEXT NOT NULL REFERENCES sediment_campaigns(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            surveyed_on TEXT NOT NULL,
            depth_mm REAL NOT NULL CHECK (depth_mm >= 0),
            grade INTEGER NOT NULL CHECK (grade >= 1 AND grade <= 5),
            surveyed_length_m REAL NOT NULL CHECK (surveyed_length_m > 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_sediment_surveys_campaign_pipe
            ON sediment_surveys(campaign_code, pipe_code);
        CREATE INDEX idx_sediment_surveys_pipe
            ON sediment_surveys(pipe_code, surveyed_on, code);
        CREATE TABLE cleansing_packages (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            name TEXT NOT NULL,
            planned_on TEXT NOT NULL,
            method TEXT NOT NULL,
            estimated_cost_cents INTEGER NOT NULL DEFAULT 0
                CHECK (estimated_cost_cents >= 0),
            crew_hours REAL NOT NULL DEFAULT 0 CHECK (crew_hours >= 0),
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_cleansing_packages_catchment
            ON cleansing_packages(catchment_code, status, planned_on);
        CREATE TABLE cleansing_package_items (
            package_code TEXT NOT NULL REFERENCES cleansing_packages(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            sequence_no INTEGER NOT NULL CHECK (sequence_no > 0),
            before_depth_mm REAL NOT NULL CHECK (before_depth_mm >= 0),
            before_survey_code TEXT REFERENCES sediment_surveys(code),
            after_depth_mm REAL CHECK (after_depth_mm IS NULL OR after_depth_mm >= 0),
            removed_kg REAL CHECK (removed_kg IS NULL OR removed_kg >= 0),
            verified_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (package_code, pipe_code),
            CHECK ((after_depth_mm IS NULL) = (verified_on IS NULL))
        );
        CREATE UNIQUE INDEX idx_cleansing_items_sequence
            ON cleansing_package_items(package_code, sequence_no);
        """,
    ),
    (
        96,
        """
        CREATE TABLE dbp_locations (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            interval_days INTEGER NOT NULL CHECK (interval_days > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_dbp_locations_plant
            ON dbp_locations(plant_code, status, kind);
        CREATE TABLE dbp_results (
            code TEXT PRIMARY KEY,
            location_code TEXT NOT NULL REFERENCES dbp_locations(code),
            sampled_on TEXT NOT NULL,
            chloroform_ug_l REAL NOT NULL CHECK (chloroform_ug_l >= 0),
            bromodichloromethane_ug_l REAL NOT NULL
                CHECK (bromodichloromethane_ug_l >= 0),
            dibromochloromethane_ug_l REAL NOT NULL
                CHECK (dibromochloromethane_ug_l >= 0),
            bromoform_ug_l REAL NOT NULL CHECK (bromoform_ug_l >= 0),
            monochloroacetic_ug_l REAL NOT NULL CHECK (monochloroacetic_ug_l >= 0),
            dichloroacetic_ug_l REAL NOT NULL CHECK (dichloroacetic_ug_l >= 0),
            trichloroacetic_ug_l REAL NOT NULL CHECK (trichloroacetic_ug_l >= 0),
            monobromoacetic_ug_l REAL NOT NULL CHECK (monobromoacetic_ug_l >= 0),
            dibromoacetic_ug_l REAL NOT NULL CHECK (dibromoacetic_ug_l >= 0),
            dose_mg_l REAL NOT NULL CHECK (dose_mg_l >= 0),
            residual_mg_l REAL NOT NULL CHECK (residual_mg_l >= 0),
            toc_mg_l REAL NOT NULL CHECK (toc_mg_l >= 0),
            temperature_c REAL NOT NULL CHECK (temperature_c >= 0 AND temperature_c <= 40),
            ph REAL NOT NULL CHECK (ph >= 0 AND ph <= 14),
            created_at TEXT NOT NULL
        );
        CREATE UNIQUE INDEX idx_dbp_results_location_day
            ON dbp_results(location_code, sampled_on);
        CREATE INDEX idx_dbp_results_day ON dbp_results(sampled_on, location_code);
        CREATE TABLE dbp_investigations (
            code TEXT PRIMARY KEY,
            location_code TEXT NOT NULL REFERENCES dbp_locations(code),
            opened_on TEXT NOT NULL,
            trigger_kind TEXT NOT NULL,
            owner TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            resolution TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK ((status = 'closed') = (closed_on IS NOT NULL))
        );
        CREATE INDEX idx_dbp_investigations_location
            ON dbp_investigations(location_code, status, opened_on);
        """,
    ),
)
