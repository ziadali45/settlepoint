"""Database schema migrations, append-only and contiguity-checked.

Each entry is ``(version, sql)``; ``store`` applies missing versions in
order, each inside its own transaction. Never edit a shipped migration:
add the next version instead, so existing databases upgrade cleanly.
"""

from __future__ import annotations

from settlepoint.schema_control import MIGRATIONS as CONTROL_MIGRATIONS
from settlepoint.schema_foundation import MIGRATIONS as FOUNDATION_MIGRATIONS
from settlepoint.schema_operations import MIGRATIONS as OPERATIONS_MIGRATIONS
from settlepoint.schema_polishing import MIGRATIONS as POLISHING_MIGRATIONS
from settlepoint.schema_process import MIGRATIONS as PROCESS_MIGRATIONS
from settlepoint.schema_resources import MIGRATIONS as RESOURCES_MIGRATIONS
from settlepoint.schema_safety import MIGRATIONS as SAFETY_MIGRATIONS
from settlepoint.schema_treatment import MIGRATIONS as TREATMENT_MIGRATIONS

MIGRATIONS: tuple[tuple[int, str], ...] = (
    *FOUNDATION_MIGRATIONS,
    *OPERATIONS_MIGRATIONS,
    *CONTROL_MIGRATIONS,
    *RESOURCES_MIGRATIONS,
    *SAFETY_MIGRATIONS,
    *PROCESS_MIGRATIONS,
    *TREATMENT_MIGRATIONS,
    *POLISHING_MIGRATIONS,
    (
        60,
        """
        CREATE TABLE grit_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_grit_units_plant
            ON grit_units(plant_code, status);
        CREATE TABLE grit_readings (
            unit_code TEXT NOT NULL REFERENCES grit_units(code),
            read_on TEXT NOT NULL,
            flow_m3d REAL NOT NULL CHECK (flow_m3d >= 0),
            grit_captured_kg REAL NOT NULL CHECK (grit_captured_kg >= 0),
            volatile_pct REAL NOT NULL
                CHECK (volatile_pct >= 0 AND volatile_pct <= 100),
            washwater_m3 REAL NOT NULL DEFAULT 0 CHECK (washwater_m3 >= 0),
            run_hours REAL NOT NULL DEFAULT 0
                CHECK (run_hours >= 0 AND run_hours <= 24),
            created_at TEXT NOT NULL,
            PRIMARY KEY (unit_code, read_on)
        );
        CREATE TABLE grit_removals (
            code TEXT PRIMARY KEY,
            unit_code TEXT NOT NULL REFERENCES grit_units(code),
            removed_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            disposal_route TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_grit_removals_unit
            ON grit_removals(unit_code, removed_on);
        """,
    ),
    (
        61,
        """
        CREATE TABLE return_liquor_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            read_on TEXT NOT NULL,
            centrate_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (centrate_flow_m3d >= 0),
            centrate_ammonia_mg_l REAL CHECK (centrate_ammonia_mg_l >= 0),
            supernatant_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (supernatant_flow_m3d >= 0),
            supernatant_ammonia_mg_l REAL
                CHECK (supernatant_ammonia_mg_l >= 0),
            thickener_liquor_flow_m3d REAL NOT NULL DEFAULT 0
                CHECK (thickener_liquor_flow_m3d >= 0),
            thickener_liquor_tss_mg_l REAL
                CHECK (thickener_liquor_tss_mg_l >= 0),
            influent_flow_m3d REAL CHECK (influent_flow_m3d >= 0),
            influent_ammonia_mg_l REAL CHECK (influent_ammonia_mg_l >= 0),
            balance_tank_level_pct REAL
                CHECK (balance_tank_level_pct >= 0
                    AND balance_tank_level_pct <= 100),
            created_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, read_on)
        );
        """,
    ),
    (
        62,
        """
        CREATE TABLE receiving_sites (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            watercourse TEXT NOT NULL,
            distance_downstream_m REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_sites_plant
            ON receiving_sites(plant_code, status, distance_downstream_m);
        CREATE TABLE receiving_limits (
            code TEXT PRIMARY KEY,
            site_code TEXT NOT NULL REFERENCES receiving_sites(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            direction TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_limits_site
            ON receiving_limits(site_code, parameter, effective_from);
        CREATE TABLE receiving_readings (
            code TEXT PRIMARY KEY,
            site_code TEXT NOT NULL REFERENCES receiving_sites(code),
            sampled_at TEXT NOT NULL,
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_receiving_readings_site
            ON receiving_readings(site_code, parameter, sampled_at);
        """,
    ),
)

# The version a fully migrated database reports; bump with each new
# migration appended above.
SCHEMA_VERSION = 62
