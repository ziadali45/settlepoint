"""SQLite persistence: transactions, audit trail, migration runner.

The migration definitions themselves live in ``schema``; this module
applies them and owns every other database interaction.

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

from settlepoint.errors import DomainError, actor_required, duplicate, internal, not_found
from settlepoint.schema import MIGRATIONS, SCHEMA_VERSION
from settlepoint.specs import (
    code_status_filters,
    format_datetime,
    now_utc,
    optional_code,
    optional_date_range,
    require_code,
)

__all__ = ["SCHEMA_VERSION", "Store", "require_actor"]

_SAVEPOINT_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_COLUMN_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
# Ordering fragments are internal literals. Allow only a column list
# (each column optionally DESC/ASC/IS NULL), optionally led by one
# CASE ranking over quoted word literals; no operators, parentheses
# or free text can reach the ORDER BY clause.
_ORDER_COLUMN = r"[a-z][a-z0-9_]*(?: DESC| ASC| IS NULL)?"
_ORDER_CASE = (
    r"CASE [a-z][a-z0-9_]*(?: WHEN '[a-z][a-z0-9_]*' THEN [0-9]+)+"
    r" ELSE [0-9]+ END, "
)
_ORDER_BY = re.compile(rf"^(?:{_ORDER_CASE})?{_ORDER_COLUMN}(?:, {_ORDER_COLUMN})*$")


def require_actor(actor: str | None) -> str:
    if actor is None or not actor.strip():
        raise actor_required()
    return actor.strip()


class Store:
    """A SQLite database handle with explicit transaction control."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn = sqlite3.connect(self.path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._depth = 0
        self._known_tables: frozenset[str] | None = None
        self._code_tables: frozenset[str] | None = None
        try:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._migrate()
        except BaseException:
            self._conn.close()
            raise
        if str(self.path) != ":memory:":
            # Owner-only whether the file was just created or already
            # existed with looser permissions; the WAL sidecars hold
            # the same data, so they get the same mode.
            self.path.chmod(0o600)
            for suffix in ("-wal", "-shm"):
                sidecar = self.path.with_name(self.path.name + suffix)
                if sidecar.exists():
                    sidecar.chmod(0o600)

    def _migrate(self) -> None:
        self._conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = self._conn.execute("SELECT version FROM schema_version").fetchone()
        current = int(row[0]) if row else 0
        versions = [version for version, _ in MIGRATIONS]
        if versions != list(range(1, len(versions) + 1)):
            raise DomainError("schema_error", "migrations are not contiguous")
        if not versions or versions[-1] != SCHEMA_VERSION:
            raise DomainError("schema_error", "SCHEMA_VERSION does not match the migrations")
        if current > SCHEMA_VERSION:
            raise DomainError(
                "schema_error",
                f"database schema {current} is newer than supported {SCHEMA_VERSION}",
            )
        for version, sql in MIGRATIONS:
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

    @property
    def _KNOWN_TABLES(self) -> frozenset[str]:
        """Every table in the migrated schema, from sqlite_master.

        Identifiers interpolated into SQL come only from this
        closed set (or the code-keyed subset below); values are
        always bound parameters. Cached after first read: the
        schema cannot change under an open store, because
        migrations run only in ``__init__`` before any access.
        """
        if self._known_tables is None:
            self._known_tables = frozenset(
                str(row[0])
                for row in self._conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                if re.fullmatch(r"[a-z][a-z0-9_]*", str(row[0]))
            )
        return self._known_tables

    @property
    def _CODE_TABLES(self) -> frozenset[str]:
        """Tables keyed by a caller-visible code, derived from the schema.

        Derived from sqlite_master rather than maintained by hand, so
        a new code-keyed table works immediately; identifiers still
        only ever come from this closed set, values are bound.
        """
        if self._code_tables is None:
            self._code_tables = frozenset(
                table
                for table in self._KNOWN_TABLES
                if any(
                    str(col[1]) == "code"
                    for col in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
                )
            )
        return self._code_tables

    def _check_table(self, table: str) -> str:
        if table not in self._CODE_TABLES:
            raise DomainError("schema_error", f"unknown table {table!r}")
        return table

    def _check_known_table(self, table: str) -> str:
        """Allowlist for tables without a code column (daily readings)."""
        if table not in self._KNOWN_TABLES:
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

        Table and filter-column identifiers come only from the closed
        schema allowlists; filter values are bound, and a ``None``
        filter value means "no constraint" (the optional-filter shape
        every list command shares).
        """
        table = self._check_table(table)
        if not _ORDER_BY.match(order_by):
            raise DomainError("schema_error", f"invalid ordering {order_by!r}")
        known_columns = set(self.table_columns(table))
        clauses: list[str] = []
        params: list[Any] = []
        for column, value in (filters or {}).items():
            if column not in known_columns:
                raise DomainError("schema_error", f"invalid column {column!r}")
            clauses.append(f"(? IS NULL OR {column} = ?)")
            params.extend((value, value))
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.query_all(f"SELECT * FROM {table}{where} ORDER BY {order_by}", params)

    def list_plant_status(
        self,
        table: str,
        order_by: str,
        plant_code: str | None,
        status: str | None,
        statuses: tuple[str, ...],
    ) -> list[dict[str, Any]]:
        """Rows of a plant-owned table filtered by plant and status."""
        filters = code_status_filters("plant_code", plant_code, "plant", status, statuses)
        return self.list_rows(table, order_by, filters)

    def insert_daily(
        self,
        table: str,
        entity: str,
        plant_code: str,
        date_column: str,
        day: str,
        values: dict[str, Any],
    ) -> None:
        """Insert one plant-day reading, refusing a duplicate day.

        Caller owns the transaction and plant lookup; the table
        must be in the schema allowlist and column names are
        validated against the strict identifier pattern.
        """
        table = self._check_known_table(table)
        columns = [date_column, *values]
        for column in columns:
            if not _COLUMN_NAME.match(column):
                raise DomainError("schema_error", f"invalid column {column!r}")
        existing = self.query_one(
            f"SELECT 1 AS x FROM {table} WHERE plant_code = ? AND {date_column} = ?",
            (plant_code, day),
        )
        if existing is not None:
            raise duplicate(entity, f"{plant_code}/{day}")
        names = ", ".join(["plant_code", date_column, *values, "created_at"])
        marks = ", ".join("?" for _ in range(len(values) + 3))
        self.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})",
            (plant_code, day, *values.values(), format_datetime(now_utc())),
        )

    def list_daily(
        self,
        table: str,
        plant_code: str | None = None,
        since: str | None = None,
        until: str | None = None,
    ) -> list[dict[str, Any]]:
        """Plant-day readings newest first, optionally plant/date filtered."""
        table = self._check_known_table(table)
        plant = optional_code(plant_code, "plant")
        return self.query_all(
            f"SELECT * FROM {table} WHERE (? IS NULL OR plant_code = ?)"
            " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
            " ORDER BY read_on DESC, plant_code",
            (plant, plant, *optional_date_range(since, until)),
        )

    def insert_row(self, table: str, values: dict[str, Any]) -> None:
        """Insert one row into a code-keyed table from a column mapping.

        Column names are module constants in every caller, but they are
        still checked against the strict identifier pattern and the
        table against the schema allowlist, so no caller-supplied text
        can reach the statement. Values are bound parameters. The
        caller owns the transaction boundary.
        """
        self._insert_mapping(self._check_table(table), values)

    def insert_reading(self, table: str, values: dict[str, Any]) -> None:
        """Insert one reading row into a known (non-code-keyed) table.

        Same identifier discipline as :meth:`insert_row`, but the
        table only has to exist in the migrated schema: daily and
        per-asset reading tables are keyed by parent plus date, not
        by a caller-visible code.
        """
        self._insert_mapping(self._check_known_table(table), values)

    def _insert_mapping(self, table: str, values: dict[str, Any]) -> None:
        """Insert ``values`` into an already-allowlisted ``table``."""
        for column in values:
            if not _COLUMN_NAME.match(column):
                raise DomainError("schema_error", f"invalid column {column!r}")
        names = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        self.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values()))

    def latest_row(
        self, table: str, key_column: str, key_value: str, date_column: str
    ) -> dict[str, Any] | None:
        """Most recent row for one parent key, by date then code."""
        table = self._check_table(table)
        for column in (key_column, date_column):
            if not _COLUMN_NAME.match(column):
                raise DomainError("schema_error", f"invalid column {column!r}")
        return self.query_one(
            f"SELECT * FROM {table} WHERE {key_column} = ?"
            f" ORDER BY {date_column} DESC, code DESC LIMIT 1",
            (key_value,),
        )

    def audit(
        self, actor: str, action: str, entity: str, entity_code: str, detail: str = ""
    ) -> None:
        self._conn.execute(
            "INSERT INTO audit_log (created_at, actor, action, entity, entity_code, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (format_datetime(now_utc()), actor, action, entity, entity_code, detail),
        )

    def table_columns(self, table: str) -> tuple[str, ...]:
        """Column names in definition order for an existing table."""
        table = self._check_known_table(table)
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        if not rows:
            raise DomainError("schema_error", f"unknown table {table!r}")
        return tuple(str(row[1]) for row in rows)

    def backup_to(self, destination: str | Path) -> None:
        """Consistent online backup to another SQLite file (WAL-safe)."""
        dest = sqlite3.connect(destination)
        try:
            self._conn.backup(dest)
        finally:
            dest.close()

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
