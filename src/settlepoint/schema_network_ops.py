"""Schema migrations 71-72: sewer flushing and standby fuel.

Migration 71 adds flushing routes over existing pipe segments,
sediment observations and flush events. Migration 72 adds standby
fuel tanks with dated level readings, deliveries, consumption and
quality tests. Each migration is delimited so it can be renumbered
without touching its SQL.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        71,
        """
        CREATE TABLE flush_routes (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            name TEXT NOT NULL,
            criticality TEXT NOT NULL DEFAULT 'medium',
            interval_days INTEGER NOT NULL CHECK (interval_days > 0),
            target_velocity_m_s REAL NOT NULL CHECK (target_velocity_m_s > 0),
            crew_size INTEGER NOT NULL CHECK (crew_size > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flush_routes_catchment
            ON flush_routes(catchment_code, status);
        CREATE TABLE flush_route_segments (
            code TEXT PRIMARY KEY,
            route_code TEXT NOT NULL REFERENCES flush_routes(code),
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            sequence_no INTEGER NOT NULL CHECK (sequence_no > 0),
            created_at TEXT NOT NULL,
            UNIQUE (route_code, pipe_code),
            UNIQUE (route_code, sequence_no)
        );
        CREATE INDEX idx_flush_segments_route
            ON flush_route_segments(route_code, sequence_no);
        CREATE INDEX idx_flush_segments_pipe
            ON flush_route_segments(pipe_code);
        CREATE TABLE sediment_observations (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            observed_on TEXT NOT NULL,
            sediment_depth_mm REAL NOT NULL CHECK (sediment_depth_mm >= 0),
            sediment_grade INTEGER NOT NULL
                CHECK (sediment_grade >= 1 AND sediment_grade <= 5),
            method TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sediment_pipe
            ON sediment_observations(pipe_code, observed_on);
        CREATE TABLE flush_events (
            code TEXT PRIMARY KEY,
            route_code TEXT NOT NULL REFERENCES flush_routes(code),
            flushed_on TEXT NOT NULL,
            water_volume_m3 REAL NOT NULL CHECK (water_volume_m3 > 0),
            duration_min REAL NOT NULL CHECK (duration_min > 0),
            velocity_m_s REAL NOT NULL CHECK (velocity_m_s > 0),
            sediment_removed_kg REAL NOT NULL
                CHECK (sediment_removed_kg >= 0),
            sediment_before_mm REAL NOT NULL
                CHECK (sediment_before_mm >= 0),
            sediment_after_mm REAL NOT NULL
                CHECK (sediment_after_mm >= 0),
            crew_hours REAL NOT NULL CHECK (crew_hours > 0),
            cost_cents INTEGER NOT NULL CHECK (cost_cents >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_flush_events_route
            ON flush_events(route_code, flushed_on);
        """,
    ),
)
