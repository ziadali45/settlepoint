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
    (
        90,
        """
        CREATE TABLE storm_monitor_days (
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            read_on TEXT NOT NULL,
            rainfall_mm REAL NOT NULL CHECK (rainfall_mm >= 0),
            monitor_uptime_pct REAL NOT NULL
                CHECK (monitor_uptime_pct >= 0 AND monitor_uptime_pct <= 100),
            gauge_status TEXT NOT NULL DEFAULT 'ok',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (catchment_code, read_on)
        );
        CREATE INDEX idx_storm_monitor_days_date
            ON storm_monitor_days(read_on, catchment_code);
        CREATE TABLE storm_return_checks (
            period_code TEXT NOT NULL REFERENCES storm_return_periods(code),
            check_key TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            checked_by TEXT NOT NULL DEFAULT '',
            checked_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (period_code, check_key)
        );
        CREATE INDEX idx_storm_checks_status
            ON storm_return_checks(period_code, status);
        CREATE TABLE storm_investigations (
            code TEXT PRIMARY KEY,
            overflow_code TEXT NOT NULL REFERENCES overflow_events(code),
            opened_on TEXT NOT NULL,
            owner TEXT NOT NULL DEFAULT '',
            due_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            root_cause TEXT NOT NULL DEFAULT '',
            finding TEXT NOT NULL DEFAULT '',
            closed_on TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (due_on >= opened_on),
            CHECK (closed_on IS NULL OR closed_on >= opened_on)
        );
        CREATE UNIQUE INDEX idx_storm_investigations_open
            ON storm_investigations(overflow_code)
            WHERE status <> 'closed';
        CREATE INDEX idx_storm_investigations_status
            ON storm_investigations(status, due_on);
        """,
    ),
)
