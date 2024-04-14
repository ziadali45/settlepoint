"""Polishing schema migrations, versions 54-62: sludge age,
clarifiers, tertiary filters, primary tanks, thickeners, training,
grit, return liquors, and receiving-water monitoring.

Append-only: never edit a shipped migration; add the next version in
the era module that owns it instead.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        54,
        """
        CREATE TABLE sludge_age_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            basin_volume_m3 REAL NOT NULL CHECK (basin_volume_m3 > 0),
            mlss_mg_l REAL NOT NULL CHECK (mlss_mg_l >= 0),
            mlvss_mg_l REAL CHECK (mlvss_mg_l >= 0),
            waste_flow_m3d REAL NOT NULL CHECK (waste_flow_m3d >= 0),
            waste_solids_mg_l REAL CHECK (waste_solids_mg_l >= 0),
            effluent_flow_m3d REAL NOT NULL CHECK (effluent_flow_m3d >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            influent_bod_kg REAL CHECK (influent_bod_kg >= 0),
            ras_flow_m3d REAL CHECK (ras_flow_m3d >= 0),
            ras_solids_mg_l REAL CHECK (ras_solids_mg_l >= 0),
            svi_ml_g REAL CHECK (svi_ml_g >= 0),
            temperature_c REAL NOT NULL DEFAULT 15
                CHECK (temperature_c >= 0 AND temperature_c <= 40),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        55,
        """
        CREATE TABLE clarifiers (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            surface_area_m2 REAL NOT NULL CHECK (surface_area_m2 > 0),
            depth_m REAL CHECK (depth_m > 0),
            max_sor_m_h REAL NOT NULL DEFAULT 1.5 CHECK (max_sor_m_h > 0),
            max_solids_loading_kg_m2_h REAL NOT NULL DEFAULT 6
                CHECK (max_solids_loading_kg_m2_h > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE clarifier_readings (
            clarifier_code TEXT NOT NULL REFERENCES clarifiers(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            ras_flow_m3d REAL NOT NULL DEFAULT 0 CHECK (ras_flow_m3d >= 0),
            mlss_mg_l REAL NOT NULL CHECK (mlss_mg_l >= 0),
            blanket_depth_m REAL CHECK (blanket_depth_m >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            scraper_run_hours REAL CHECK (scraper_run_hours >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (clarifier_code, read_on)
        );
        """,
    ),
    (
        56,
        """
        CREATE TABLE tertiary_filters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'sand',
            media_area_m2 REAL NOT NULL CHECK (media_area_m2 > 0),
            max_filtration_rate_m_h REAL NOT NULL DEFAULT 10
                CHECK (max_filtration_rate_m_h > 0),
            max_headloss_m REAL NOT NULL DEFAULT 2.5
                CHECK (max_headloss_m > 0),
            target_tss_mg_l REAL NOT NULL DEFAULT 10
                CHECK (target_tss_mg_l > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE TABLE tertiary_filter_readings (
            filter_code TEXT NOT NULL REFERENCES tertiary_filters(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            influent_tss_mg_l REAL CHECK (influent_tss_mg_l >= 0),
            effluent_tss_mg_l REAL CHECK (effluent_tss_mg_l >= 0),
            headloss_m REAL CHECK (headloss_m >= 0),
            turbidity_ntu REAL CHECK (turbidity_ntu >= 0),
            run_hours REAL CHECK (run_hours >= 0),
            created_at TEXT NOT NULL,
            PRIMARY KEY (filter_code, read_on)
        );
        CREATE TABLE tertiary_filter_backwashes (
            code TEXT PRIMARY KEY,
            filter_code TEXT NOT NULL REFERENCES tertiary_filters(code),
            washed_at TEXT NOT NULL,
            duration_min REAL NOT NULL CHECK (duration_min > 0),
            water_used_m3 REAL NOT NULL CHECK (water_used_m3 >= 0),
            headloss_before_m REAL CHECK (headloss_before_m >= 0),
            headloss_after_m REAL CHECK (headloss_after_m >= 0),
            created_at TEXT NOT NULL
        );
        """,
    ),
)
