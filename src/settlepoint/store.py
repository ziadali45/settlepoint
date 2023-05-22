"""SQLite persistence: schema, migrations, transactions, audit trail.

One transaction boundary per multi-row write. ``Store.transaction`` issues
``BEGIN IMMEDIATE`` so check-then-write rules re-read inside the write lock;
nested calls join the outer transaction instead of committing early.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from settlepoint.errors import DomainError, actor_required, internal, not_found
from settlepoint.specs import format_datetime, now_utc, require_code

SCHEMA_VERSION = 11

_SAVEPOINT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_COLUMN_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
# Ordering fragments are internal literals; allow column lists and the
# CASE severity ranking, nothing else.
_ORDER_BY = re.compile(r"^[A-Za-z0-9_ ,.'()=<>]+$")

_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE plants (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            design_flow_m3d REAL NOT NULL CHECK (design_flow_m3d > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE TABLE process_units (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            capacity_m3d REAL NOT NULL CHECK (capacity_m3d > 0),
            status TEXT NOT NULL DEFAULT 'in_service',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_units_plant ON process_units(plant_code);
        CREATE TABLE assets (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            criticality TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'operational',
            installed_on TEXT,
            next_service_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_assets_plant ON assets(plant_code);
        CREATE INDEX idx_assets_service ON assets(next_service_on);
        CREATE TABLE permits (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            authority TEXT NOT NULL,
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_permits_plant ON permits(plant_code);
        CREATE TABLE permit_limits (
            permit_code TEXT NOT NULL REFERENCES permits(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            averaging TEXT NOT NULL DEFAULT 'daily',
            PRIMARY KEY (permit_code, parameter, averaging)
        );
        CREATE TABLE samples (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            point TEXT NOT NULL,
            sampled_at TEXT NOT NULL,
            sampler TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_samples_plant_time ON samples(plant_code, sampled_at);
        CREATE TABLE lab_results (
            sample_code TEXT NOT NULL REFERENCES samples(code),
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (sample_code, parameter)
        );
        CREATE TABLE chemicals (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            unit TEXT NOT NULL,
            reorder_level REAL NOT NULL DEFAULT 0 CHECK (reorder_level >= 0),
            unit_cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (unit_cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE TABLE chemical_stock (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            quantity REAL NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            PRIMARY KEY (plant_code, chemical_code)
        );
        CREATE TABLE chemical_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plant_code TEXT NOT NULL,
            chemical_code TEXT NOT NULL,
            delta REAL NOT NULL,
            reason TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_movements_plant ON chemical_movements(plant_code, chemical_code);
        CREATE TABLE work_orders (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            asset_code TEXT REFERENCES assets(code),
            title TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            status TEXT NOT NULL DEFAULT 'open',
            due_on TEXT,
            assignee TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX idx_work_orders_status ON work_orders(status, due_on);
        CREATE TABLE incidents (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            title TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'minor',
            status TEXT NOT NULL DEFAULT 'open',
            description TEXT NOT NULL DEFAULT '',
            resolution TEXT NOT NULL DEFAULT '',
            opened_at TEXT NOT NULL,
            closed_at TEXT
        );
        CREATE INDEX idx_incidents_plant ON incidents(plant_code, status);
        CREATE TABLE operators (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            licence_level TEXT NOT NULL DEFAULT 'operator',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE shifts (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            operator_code TEXT NOT NULL REFERENCES operators(code),
            role TEXT NOT NULL DEFAULT 'operator',
            starts_at TEXT NOT NULL,
            ends_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_shifts_operator ON shifts(operator_code, starts_at);
        CREATE INDEX idx_shifts_plant ON shifts(plant_code, starts_at);
        CREATE TABLE flow_readings (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            reading_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            rainfall_mm REAL NOT NULL DEFAULT 0 CHECK (rainfall_mm >= 0),
            PRIMARY KEY (plant_code, reading_date)
        );
        CREATE TABLE customers (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE invoices (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            total_cents INTEGER NOT NULL DEFAULT 0 CHECK (total_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_invoices_customer ON invoices(customer_code, status);
        CREATE TABLE invoice_lines (
            invoice_code TEXT NOT NULL REFERENCES invoices(code),
            line_no INTEGER NOT NULL,
            description TEXT NOT NULL,
            quantity REAL NOT NULL CHECK (quantity >= 0),
            unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
            amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
            PRIMARY KEY (invoice_code, line_no)
        );
        CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_code TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX idx_audit_entity ON audit_log(entity, entity_code);
        """,
    ),
    (
        2,
        """
        CREATE TABLE catchments (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            area_ha REAL NOT NULL CHECK (area_ha > 0),
            population_equivalent INTEGER NOT NULL DEFAULT 0
                CHECK (population_equivalent >= 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_catchments_plant ON catchments(plant_code);
        CREATE TABLE manholes (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            location TEXT NOT NULL DEFAULT '',
            depth_m REAL NOT NULL CHECK (depth_m > 0),
            cover_level_m REAL NOT NULL,
            invert_level_m REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'operational',
            created_at TEXT NOT NULL,
            CHECK (cover_level_m > invert_level_m)
        );
        CREATE INDEX idx_manholes_catchment ON manholes(catchment_code);
        CREATE TABLE pipe_segments (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            upstream_manhole_code TEXT NOT NULL REFERENCES manholes(code),
            downstream_manhole_code TEXT NOT NULL REFERENCES manholes(code),
            diameter_mm INTEGER NOT NULL CHECK (diameter_mm > 0),
            length_m REAL NOT NULL CHECK (length_m > 0),
            material TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_service',
            installed_on TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (upstream_manhole_code, downstream_manhole_code),
            CHECK (upstream_manhole_code != downstream_manhole_code)
        );
        CREATE INDEX idx_pipes_catchment ON pipe_segments(catchment_code);
        CREATE INDEX idx_pipes_upstream ON pipe_segments(upstream_manhole_code);
        CREATE INDEX idx_pipes_downstream ON pipe_segments(downstream_manhole_code);
        CREATE TABLE pipe_inspections (
            code TEXT PRIMARY KEY,
            pipe_code TEXT NOT NULL REFERENCES pipe_segments(code),
            inspected_on TEXT NOT NULL,
            method TEXT NOT NULL,
            condition_grade INTEGER NOT NULL CHECK (condition_grade BETWEEN 1 AND 5),
            defects TEXT NOT NULL DEFAULT '',
            inspector TEXT NOT NULL,
            next_due_on TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_inspections_pipe ON pipe_inspections(pipe_code, inspected_on);
        CREATE INDEX idx_inspections_due ON pipe_inspections(next_due_on);
        CREATE TABLE overflow_events (
            code TEXT PRIMARY KEY,
            catchment_code TEXT NOT NULL REFERENCES catchments(code),
            manhole_code TEXT REFERENCES manholes(code),
            started_at TEXT NOT NULL,
            ended_at TEXT,
            estimated_volume_m3 REAL NOT NULL DEFAULT 0
                CHECK (estimated_volume_m3 >= 0),
            cause TEXT NOT NULL,
            receiving_water TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_overflows_catchment ON overflow_events(catchment_code, started_at);
        CREATE INDEX idx_overflows_status ON overflow_events(status);
        """,
    ),
    (
        3,
        """
        CREATE TABLE sludge_batches (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            unit_code TEXT REFERENCES process_units(code),
            produced_on TEXT NOT NULL,
            wet_tonnes REAL NOT NULL CHECK (wet_tonnes > 0),
            dry_solids_pct REAL NOT NULL
                CHECK (dry_solids_pct > 0 AND dry_solids_pct <= 100),
            status TEXT NOT NULL DEFAULT 'stored',
            disposal_route TEXT,
            disposed_on TEXT,
            contractor TEXT NOT NULL DEFAULT '',
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_sludge_plant ON sludge_batches(plant_code, produced_on);
        CREATE INDEX idx_sludge_status ON sludge_batches(status);
        CREATE TABLE energy_meters (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            unit TEXT NOT NULL,
            tariff_millicents_per_unit INTEGER NOT NULL DEFAULT 0
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_energy_meters_plant ON energy_meters(plant_code);
        CREATE TABLE energy_readings (
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            reading_date TEXT NOT NULL,
            consumption REAL NOT NULL CHECK (consumption >= 0),
            cost_cents INTEGER NOT NULL DEFAULT 0 CHECK (cost_cents >= 0),
            PRIMARY KEY (meter_code, reading_date)
        );
        CREATE INDEX idx_energy_readings_date ON energy_readings(reading_date);
        """,
    ),
    (
        4,
        """
        CREATE TABLE trade_consents (
            code TEXT PRIMARY KEY,
            customer_code TEXT NOT NULL REFERENCES customers(code),
            plant_code TEXT NOT NULL REFERENCES plants(code),
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            max_daily_flow_m3 REAL NOT NULL CHECK (max_daily_flow_m3 > 0),
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_consents_customer ON trade_consents(customer_code);
        CREATE INDEX idx_consents_plant ON trade_consents(plant_code, status);
        CREATE TABLE consent_limits (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            parameter TEXT NOT NULL,
            limit_value REAL NOT NULL CHECK (limit_value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, parameter)
        );
        CREATE TABLE consent_discharges (
            consent_code TEXT NOT NULL REFERENCES trade_consents(code),
            discharge_date TEXT NOT NULL,
            flow_m3 REAL NOT NULL CHECK (flow_m3 >= 0),
            PRIMARY KEY (consent_code, discharge_date)
        );
        CREATE INDEX idx_discharges_date ON consent_discharges(discharge_date);
        CREATE TABLE consent_results (
            consent_code TEXT NOT NULL,
            discharge_date TEXT NOT NULL,
            parameter TEXT NOT NULL,
            value REAL NOT NULL CHECK (value >= 0),
            unit TEXT NOT NULL,
            PRIMARY KEY (consent_code, discharge_date, parameter),
            FOREIGN KEY (consent_code, discharge_date)
                REFERENCES consent_discharges(consent_code, discharge_date)
        );
        """,
    ),
    (
        5,
        """
        CREATE TABLE sampling_schedules (
            code TEXT PRIMARY KEY,
            plant_code TEXT NOT NULL REFERENCES plants(code),
            point TEXT NOT NULL,
            parameter TEXT NOT NULL,
            frequency_days INTEGER NOT NULL CHECK (frequency_days > 0),
            starts_on TEXT NOT NULL,
            next_due_on TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_schedules_plant ON sampling_schedules(plant_code, active);
        CREATE INDEX idx_schedules_due ON sampling_schedules(next_due_on);
        CREATE TABLE custody_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sample_code TEXT NOT NULL REFERENCES samples(code),
            handed_from TEXT NOT NULL,
            handed_to TEXT NOT NULL,
            handed_at TEXT NOT NULL,
            condition TEXT NOT NULL DEFAULT 'sealed',
            seal_code TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_custody_sample ON custody_events(sample_code, handed_at);
        """,
    ),
    (
        6,
        """
        ALTER TABLE assets ADD COLUMN purchase_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (purchase_cost_cents >= 0);
        ALTER TABLE assets ADD COLUMN residual_value_cents INTEGER NOT NULL DEFAULT 0
            CHECK (residual_value_cents >= 0);
        ALTER TABLE assets ADD COLUMN useful_life_years REAL
            CHECK (useful_life_years IS NULL OR useful_life_years > 0);
        ALTER TABLE assets ADD COLUMN replacement_cost_cents INTEGER NOT NULL DEFAULT 0
            CHECK (replacement_cost_cents >= 0);
        """,
    ),
    (
        7,
        """
        CREATE TABLE permit_renewals (
            code TEXT PRIMARY KEY,
            permit_code TEXT NOT NULL REFERENCES permits(code),
            status TEXT NOT NULL DEFAULT 'draft',
            submitted_on TEXT,
            requested_expires_on TEXT NOT NULL,
            decision_on TEXT,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_renewals_permit ON permit_renewals(permit_code, status);
        CREATE TABLE operator_certifications (
            code TEXT PRIMARY KEY,
            operator_code TEXT NOT NULL REFERENCES operators(code),
            kind TEXT NOT NULL,
            issuer TEXT NOT NULL DEFAULT '',
            issued_on TEXT NOT NULL,
            expires_on TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CHECK (expires_on > issued_on)
        );
        CREATE INDEX idx_certs_operator ON operator_certifications(operator_code);
        CREATE INDEX idx_certs_expiry ON operator_certifications(expires_on);
        """,
    ),
    (
        8,
        """
        CREATE TABLE sludge_manifests (
            code TEXT PRIMARY KEY,
            batch_code TEXT NOT NULL REFERENCES sludge_batches(code),
            carrier TEXT NOT NULL,
            vehicle TEXT NOT NULL DEFAULT '',
            destination TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'prepared',
            departed_at TEXT,
            arrived_at TEXT,
            received_wet_tonnes REAL
                CHECK (received_wet_tonnes IS NULL OR received_wet_tonnes >= 0),
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_manifests_batch ON sludge_manifests(batch_code, status);
        """,
    ),
    (
        9,
        """
        CREATE TABLE energy_tariff_periods (
            code TEXT PRIMARY KEY,
            meter_code TEXT NOT NULL REFERENCES energy_meters(code),
            starts_on TEXT NOT NULL,
            ends_on TEXT,
            tariff_millicents_per_unit INTEGER NOT NULL
                CHECK (tariff_millicents_per_unit >= 0),
            created_at TEXT NOT NULL,
            CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX idx_tariffs_meter ON energy_tariff_periods(meter_code, starts_on);
        """,
    ),
    (
        10,
        """
        CREATE TABLE actor_roles (
            actor TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        11,
        """
        CREATE TABLE dosing_targets (
            plant_code TEXT NOT NULL REFERENCES plants(code),
            chemical_code TEXT NOT NULL REFERENCES chemicals(code),
            target_mg_per_l REAL NOT NULL CHECK (target_mg_per_l > 0),
            tolerance_pct REAL NOT NULL CHECK (tolerance_pct >= 0),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (plant_code, chemical_code)
        );
        """,
    ),
)


def require_actor(actor: str | None) -> str:
    if actor is None or not actor.strip():
        raise actor_required()
    return actor.strip()


class Store:
    """A SQLite database handle with explicit transaction control."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        existed = self.path.exists()
        self._conn = sqlite3.connect(self.path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._depth = 0
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._migrate()
        except BaseException:
            self._conn.close()
            raise
        if not existed and str(self.path) != ":memory:":
            self.path.chmod(0o600)

    def _migrate(self) -> None:
        self._conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        current = int(row[0]) if row else 0
        versions = [version for version, _ in _MIGRATIONS]
        if versions != list(range(1, len(versions) + 1)):
            raise DomainError("schema_error", "migrations are not contiguous")
        if current > SCHEMA_VERSION:
            raise DomainError(
                "schema_error",
                f"database schema {current} is newer than supported {SCHEMA_VERSION}",
            )
        for version, sql in _MIGRATIONS:
            if version <= current:
                continue
            # executescript implicitly commits any open transaction first, so
            # the transaction boundary must live inside the script itself.
            script = (
                "BEGIN IMMEDIATE;\n"
                + sql
                + "\nDELETE FROM schema_version;"
                + f"\nINSERT INTO schema_version (version) VALUES ({int(version)});"
                + "\nCOMMIT;"
            )
            try:
                self._conn.executescript(script)
            except BaseException:
                if self._conn.in_transaction:
                    self._conn.execute("ROLLBACK")
                raise

    @contextmanager
    def transaction(self) -> Iterator[None]:
        if self._depth > 0:
            self._depth += 1
            try:
                yield
            finally:
                self._depth -= 1
            return
        self._conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")
        finally:
            self._depth = 0

    @contextmanager
    def savepoint(self, name: str) -> Iterator[None]:
        # Savepoint names cannot be bound parameters, so the identifier
        # is validated against a strict pattern before interpolation.
        if not _SAVEPOINT_NAME.match(name):
            raise DomainError("schema_error", f"invalid savepoint name {name!r}")
        self._conn.execute(f"SAVEPOINT {name}")
        try:
            yield
        except BaseException:
            self._conn.execute(f"ROLLBACK TO {name}")
            self._conn.execute(f"RELEASE {name}")
            raise
        else:
            self._conn.execute(f"RELEASE {name}")

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, params)

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> dict[str, Any] | None:
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None

    def query_all(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def query_one_required(
        self, sql: str, params: Sequence[Any] = (), *, what: str = "aggregate row"
    ) -> dict[str, Any]:
        """One row that must exist (aggregates always return a row).

        A missing row means a broken invariant, so it raises the typed
        internal error instead of relying on ``assert`` (stripped
        under ``python -O``) or crashing on ``None`` downstream.
        """
        row = self.query_one(sql, params)
        if row is None:
            raise internal(f"expected {what} to exist")
        return row

    # Tables keyed by a caller-visible code; identifiers only ever come
    # from this closed allowlist, values are always bound parameters.
    _CODE_TABLES = frozenset(
        {
            "plants",
            "process_units",
            "assets",
            "permits",
            "samples",
            "chemicals",
            "work_orders",
            "incidents",
            "operators",
            "shifts",
            "customers",
            "invoices",
            "catchments",
            "manholes",
            "pipe_segments",
            "pipe_inspections",
            "overflow_events",
            "sludge_batches",
            "energy_meters",
            "trade_consents",
            "sampling_schedules",
            "permit_renewals",
            "operator_certifications",
            "sludge_manifests",
            "energy_tariff_periods",
        }
    )

    def _check_table(self, table: str) -> str:
        if table not in self._CODE_TABLES:
            raise DomainError("schema_error", f"unknown table {table!r}")
        return table

    def exists(self, table: str, code: str) -> bool:
        row = self._conn.execute(
            f"SELECT 1 FROM {self._check_table(table)} WHERE code = ?", (code,)
        ).fetchone()
        return row is not None

    def fetch_code(self, table: str, entity: str, code: str) -> dict[str, Any]:
        """Fetch one row by code or raise the typed not_found error."""
        code = require_code(code)
        row = self.query_one(f"SELECT * FROM {self._check_table(table)} WHERE code = ?", (code,))
        if row is None:
            raise not_found(entity, code)
        return row

    def list_rows(
        self, table: str, order_by: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        """All rows of a code table, optionally filtered by equality.

        Table and column identifiers come only from closed allowlists /
        strict patterns; filter values are bound, and a ``None`` filter
        value means "no constraint" (the optional-filter shape every
        list command shares).
        """
        table = self._check_table(table)
        if not _ORDER_BY.match(order_by):
            raise DomainError("schema_error", f"invalid ordering {order_by!r}")
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (filters or {}).items():
            if not _COLUMN_NAME.match(column):
                raise DomainError("schema_error", f"invalid column {column!r}")
            clauses.append(f"(? IS NULL OR {column} = ?)")
            params.extend((value, value))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.query_all(f"SELECT * FROM {table}{where} ORDER BY {order_by}", params)

    def audit(
        self, actor: str, action: str, entity: str, entity_code: str, detail: str = ""
    ) -> None:
        self._conn.execute(
            "INSERT INTO audit_log (created_at, actor, action, entity, entity_code, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (format_datetime(now_utc()), actor, action, entity, entity_code, detail),
        )

    def integrity_check(self) -> str:
        row = self._conn.execute("PRAGMA integrity_check").fetchone()
        return str(row[0]) if row else "unknown"

    def schema_version(self) -> int:
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        return int(row[0]) if row else 0

    def foreign_key_violations(self) -> int:
        rows = self._conn.execute("PRAGMA foreign_key_check").fetchall()
        return len(rows)

    # Read-only pragmas the health report may ask for; identifiers only
    # ever come from this closed allowlist.
    _READABLE_PRAGMAS = frozenset({"journal_mode", "page_count", "freelist_count", "user_version"})

    def pragma_value(self, name: str) -> str:
        if name not in self._READABLE_PRAGMAS:
            raise DomainError("schema_error", f"unknown pragma {name!r}")
        row = self._conn.execute(f"PRAGMA {name}").fetchone()
        return str(row[0]) if row else ""

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
