"""Schema migrations 89-90: storm overflow compliance reporting.

A return period freezes one row per catchment so a submitted return
never moves when later overflow edits land; targets are effective
dated so classification judges a period against the target that was
in force, and monitor days carry the rainfall and event-duration
uptime a completeness score is measured against.
"""

from __future__ import annotations

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        89,
        """
        CREATE TABLE storm_targets (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            effective_from TEXT NOT NULL,
            effective_to TEXT,
            max_spills INTEGER NOT NULL CHECK (max_spills >= 0),
            max_duration_hours REAL NOT NULL CHECK (max_duration_hours >= 0),
            max_dry_spills INTEGER NOT NULL DEFAULT 0
                CHECK (max_dry_spills >= 0),
            created_at TEXT NOT NULL,
            CHECK (effective_to IS NULL OR effective_to >= effective_from)
        );
        CREATE UNIQUE INDEX idx_storm_targets_unique
            ON storm_targets(catchment_code, effective_from);
        CREATE INDEX idx_storm_targets_catchment
            ON storm_targets(catchment_code, effective_from, effective_to);
        CREATE TABLE storm_return_periods (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            kind TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            prepared_by TEXT NOT NULL DEFAULT '',
            signed_off_by TEXT NOT NULL DEFAULT '',
            signed_off_on TEXT,
            submitted_on TEXT,
            superseded_by TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (period_end >= period_start),
            CHECK (due_on >= period_end)
        );
        CREATE UNIQUE INDEX idx_storm_periods_unique
            ON storm_return_periods(plant_code, kind, period_start, period_end)
            WHERE status <> 'superseded';
        CREATE INDEX idx_storm_periods_plant
            ON storm_return_periods(plant_code, period_start, status);
        CREATE TABLE storm_return_snapshots (
            period_code TEXT NOT NULL REFERENCES storm_return_periods(code),
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            target_code TEXT REFERENCES storm_targets(code),
            spills INTEGER NOT NULL CHECK (spills >= 0),
            dry_spills INTEGER NOT NULL CHECK (dry_spills >= 0),
            open_spills INTEGER NOT NULL CHECK (open_spills >= 0),
            missing_duration INTEGER NOT NULL CHECK (missing_duration >= 0),
            total_duration_hours REAL NOT NULL CHECK (total_duration_hours >= 0),
            longest_duration_hours REAL NOT NULL
                CHECK (longest_duration_hours >= 0),
            volume_m3 REAL NOT NULL CHECK (volume_m3 >= 0),
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            monitor_days INTEGER NOT NULL CHECK (monitor_days >= 0),
            expected_days INTEGER NOT NULL CHECK (expected_days > 0),
            completeness_pct REAL NOT NULL
                CHECK (completeness_pct >= 0 AND completeness_pct <= 100),
            classification TEXT NOT NULL,
            frozen_at TEXT NOT NULL,
            PRIMARY KEY (period_code, catchment_code)
        );
        CREATE INDEX idx_storm_snapshots_catchment
            ON storm_return_snapshots(catchment_code, classification);
        """,
    ),
)
