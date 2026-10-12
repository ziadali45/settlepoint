"""Store edge paths: migration guards, damaged files, stale allowlist."""

from __future__ import annotations

import logging
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from settlepoint import store as store_module
from settlepoint.errors import DomainError
from settlepoint.logging_setup import _normalise_event, get_logger
from settlepoint.store import SCHEMA_VERSION, Store


def test_newer_schema_database_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    with Store(path) as store, store.transaction():
        store.execute("UPDATE schema_version SET version = 999")
    with pytest.raises(DomainError) as exc:
        Store(path)
    assert exc.value.code == "schema_error"
    assert exc.value.message == (f"database schema 999 is newer than supported {SCHEMA_VERSION}")


def test_damaged_database_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    path.write_bytes(b"this is not a sqlite database" * 16)
    with pytest.raises(sqlite3.DatabaseError):
        Store(path)


def test_non_contiguous_migrations_are_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "MIGRATIONS", ((2, "CREATE TABLE probe (a INTEGER);"),))
    with pytest.raises(DomainError) as exc:
        Store(tmp_path / "ops.db")
    assert exc.value.code == "schema_error"
    assert exc.value.message == "migrations are not contiguous"


def test_schema_version_mismatch_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One migration cannot satisfy the shipped SCHEMA_VERSION.
    monkeypatch.setattr(store_module, "MIGRATIONS", ((1, "CREATE TABLE probe (a INTEGER);"),))
    with pytest.raises(DomainError) as exc:
        Store(tmp_path / "one.db")
    assert exc.value.message == "SCHEMA_VERSION does not match the migrations"
    monkeypatch.setattr(store_module, "MIGRATIONS", ())
    with pytest.raises(DomainError) as exc:
        Store(tmp_path / "none.db")
    assert exc.value.message == "SCHEMA_VERSION does not match the migrations"


def test_failed_migration_rolls_back_its_ddl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        store_module,
        "MIGRATIONS",
        ((1, "CREATE TABLE probe (a INTEGER);\nINSERT INTO missing VALUES (1);"),),
    )
    monkeypatch.setattr(store_module, "SCHEMA_VERSION", 1)
    path = tmp_path / "ops.db"
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    conn = sqlite3.connect(path)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        versions = conn.execute("SELECT version FROM schema_version").fetchall()
    finally:
        conn.close()
    # The CREATE TABLE inside the failed migration did not survive.
    assert "probe" not in tables
    assert versions == []
    # A migration that fails after its own COMMIT leaves no open
    # transaction to roll back, and still surfaces the failure.
    monkeypatch.setattr(
        store_module, "MIGRATIONS", ((1, "COMMIT;\nINSERT INTO missing VALUES (1);"),)
    )
    with pytest.raises(sqlite3.OperationalError):
        Store(tmp_path / "committed.db")


def test_table_columns_after_table_dropped(store: Store) -> None:
    assert "actor" in store.table_columns("audit_log")
    store.execute("DROP TABLE audit_log")
    # The cached allowlist still names the table, but the live
    # schema no longer has its columns: a typed schema error.
    with pytest.raises(DomainError) as exc:
        store.table_columns("audit_log")
    assert exc.value.code == "schema_error"
    assert exc.value.message == "unknown table 'audit_log'"


def test_sidecars_tightened_and_memory_store_opens(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    with Store(path):
        pass
    sidecars = [path.with_name(path.name + suffix) for suffix in ("-wal", "-shm")]
    for sidecar in sidecars:
        sidecar.write_bytes(b"x" * 64)
        sidecar.chmod(0o644)
    with Store(path) as store:
        assert store.integrity_check() == "ok"
        for sidecar in sidecars:
            assert stat.S_IMODE(sidecar.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)
    # With only one sidecar present, the missing one is skipped and
    # the present one is still tightened.
    sidecars[0].unlink(missing_ok=True)
    sidecars[1].write_bytes(b"x" * 64)
    sidecars[1].chmod(0o644)
    with Store(path):
        assert stat.S_IMODE(sidecars[1].stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)
    with Store(":memory:") as memory:
        assert memory.schema_version() == SCHEMA_VERSION


def test_get_logger_returns_named_stdlib_logger() -> None:
    assert get_logger() is logging.getLogger("settlepoint")
    assert get_logger("settlepoint.cli").name == "settlepoint.cli"


def test_normalise_event_keeps_non_string_level() -> None:
    event = _normalise_event(None, "info", {"event": "started", "level": 20, "actor": "alice"})
    # A numeric level is left as-is, unlisted fields are dropped,
    # and the structlog event becomes the message.
    assert event == {"message": "started", "level": 20}
