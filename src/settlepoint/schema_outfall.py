"""Schema migrations 99-100: outfall and diffuser management.

Version 99 adds the outfall register (receiving water, diffuser
geometry and the consent dilution/availability floors each
outfall is judged against), the diffuser port inspections that
measure blockage and damage, and the effluent plume observations
that measure achieved dilution. Version 100 adds the maintenance
campaigns and their tasks, plus tide-window discharge scheduling
records.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        99,
        """
        CREATE TABLE outfalls (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            receiving_water TEXT NOT NULL,
            water_kind TEXT NOT NULL,
            consent_ref TEXT NOT NULL,
            diffuser_ports INTEGER NOT NULL CHECK (diffuser_ports > 0),
            port_diameter_mm REAL NOT NULL CHECK (port_diameter_mm > 0),
            depth_m REAL NOT NULL CHECK (depth_m > 0),
            offshore_length_m REAL NOT NULL CHECK (offshore_length_m >= 0),
            min_dilution_factor REAL NOT NULL CHECK (min_dilution_factor > 0),
            min_port_availability_pct REAL NOT NULL
                CHECK (min_port_availability_pct > 0
                    AND min_port_availability_pct <= 100),
            inspection_interval_days INTEGER NOT NULL
                CHECK (inspection_interval_days > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_outfalls_plant
            ON outfalls(plant_code, status, water_kind);
        CREATE TABLE diffuser_inspections (
            code TEXT PRIMARY KEY,
            outfall_code TEXT NOT NULL REFERENCES outfalls(code),
            inspected_on TEXT NOT NULL,
            method TEXT NOT NULL,
            inspector TEXT NOT NULL,
            ports_inspected INTEGER NOT NULL CHECK (ports_inspected > 0),
            ports_blocked INTEGER NOT NULL CHECK (ports_blocked >= 0),
            ports_damaged INTEGER NOT NULL CHECK (ports_damaged >= 0),
            max_blockage_pct REAL NOT NULL
                CHECK (max_blockage_pct >= 0 AND max_blockage_pct <= 100),
            finding TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            CHECK (ports_blocked + ports_damaged <= ports_inspected)
        );
        CREATE INDEX idx_diffuser_inspections_outfall
            ON diffuser_inspections(outfall_code, inspected_on, code);
        CREATE TABLE plume_observations (
            code TEXT PRIMARY KEY,
            outfall_code TEXT NOT NULL REFERENCES outfalls(code),
            observed_on TEXT NOT NULL,
            tide_state TEXT NOT NULL,
            method TEXT NOT NULL,
            effluent_flow_m3d REAL NOT NULL CHECK (effluent_flow_m3d >= 0),
            current_speed_m_s REAL NOT NULL CHECK (current_speed_m_s >= 0),
            measured_dilution REAL NOT NULL CHECK (measured_dilution > 0),
            mixing_zone_distance_m REAL NOT NULL
                CHECK (mixing_zone_distance_m >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_plume_observations_outfall
            ON plume_observations(outfall_code, observed_on, code);
        CREATE INDEX idx_plume_observations_day
            ON plume_observations(observed_on, outfall_code);
        """,
    ),
    (
        100,
        """
        CREATE TABLE outfall_campaigns (
            code TEXT PRIMARY KEY,
            outfall_code TEXT NOT NULL REFERENCES outfalls(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            owner TEXT NOT NULL,
            starts_on TEXT NOT NULL,
            ends_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL,
            CHECK (ends_on >= starts_on)
        );
        CREATE INDEX idx_outfall_campaigns_outfall
            ON outfall_campaigns(outfall_code, status, starts_on);
        CREATE TABLE outfall_campaign_tasks (
            code TEXT PRIMARY KEY,
            campaign_code TEXT NOT NULL
                REFERENCES outfall_campaigns(code),
            title TEXT NOT NULL,
            owner TEXT NOT NULL,
            due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            completed_on TEXT,
            created_at TEXT NOT NULL,
            CHECK ((status = 'complete') = (completed_on IS NOT NULL))
        );
        CREATE INDEX idx_outfall_campaign_tasks_campaign
            ON outfall_campaign_tasks(campaign_code, status, due_on);
        CREATE TABLE tide_discharge_windows (
            code TEXT PRIMARY KEY,
            outfall_code TEXT NOT NULL REFERENCES outfalls(code),
            opens_at TEXT NOT NULL,
            closes_at TEXT NOT NULL,
            tide_state TEXT NOT NULL,
            tide_height_m REAL NOT NULL
                CHECK (tide_height_m >= -15 AND tide_height_m <= 20),
            planned_volume_m3 REAL NOT NULL CHECK (planned_volume_m3 >= 0),
            actual_volume_m3 REAL CHECK (actual_volume_m3 >= 0),
            status TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL,
            CHECK (closes_at > opens_at),
            CHECK (status <> 'complete' OR actual_volume_m3 IS NOT NULL)
        );
        CREATE INDEX idx_tide_discharge_windows_outfall
            ON tide_discharge_windows(outfall_code, status, opens_at);
        """,
    ),
)
