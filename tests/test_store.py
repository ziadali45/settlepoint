"""Store: schema creation, transactions, audit, actor requirement."""

from __future__ import annotations

import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from settlepoint import plants
from settlepoint.errors import DomainError
from settlepoint.store import Store, require_actor
from tests.conftest import ACTOR


def test_new_database_is_private_and_intact(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    with Store(path) as store:
        assert store.integrity_check() == "ok"
    assert stat.S_IMODE(path.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)


def test_reopening_tightens_permissions(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    with Store(path):
        pass
    path.chmod(0o644)
    with Store(path):
        assert stat.S_IMODE(path.stat().st_mode) == (0o600 if sys.platform != "win32" else 0o666)


def test_reopening_keeps_data(tmp_path: Path) -> None:
    path = tmp_path / "ops.db"
    with Store(path) as store, store.transaction():
        store.execute(
            "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
            ("ACME", "Acme", "2026-01-01T00:00:00Z"),
        )
    with Store(path) as store:
        row = store.query_one("SELECT name FROM customers WHERE code = ?", ("ACME",))
        assert row == {"name": "Acme"}


def test_transaction_rolls_back_on_error(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store:
        with pytest.raises(RuntimeError), store.transaction():
            store.execute(
                "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
                ("ACME", "Acme", "2026-01-01T00:00:00Z"),
            )
            raise RuntimeError("boom")
        assert store.query_all("SELECT * FROM customers") == []


def test_nested_transaction_joins_outer(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store:
        with pytest.raises(RuntimeError), store.transaction():
            with store.transaction():
                store.execute(
                    "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
                    ("ACME", "Acme", "2026-01-01T00:00:00Z"),
                )
            raise RuntimeError("outer fails after inner succeeded")
        assert store.query_all("SELECT * FROM customers") == []


def test_savepoint_rolls_back_one_row(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store, store.transaction():
        store.execute(
            "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
            ("KEEP", "Keep", "2026-01-01T00:00:00Z"),
        )
        with pytest.raises(RuntimeError), store.savepoint("row"):
            store.execute(
                "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
                ("DROP", "Drop", "2026-01-01T00:00:00Z"),
            )
            raise RuntimeError("bad row")
    with Store(tmp_path / "ops.db") as store:
        codes = [r["code"] for r in store.query_all("SELECT code FROM customers")]
        assert codes == ["KEEP"]


def test_actor_required_for_mutations() -> None:
    assert require_actor(" alice ") == "alice"
    for bad in (None, "", "   "):
        with pytest.raises(DomainError) as exc:
            require_actor(bad)
        assert exc.value.code == "actor_required"


def test_exists_rejects_unknown_table(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store:
        assert store.exists("plants", "NOPE") is False
        with pytest.raises(DomainError):
            store.exists("plants; DROP TABLE plants", "X")


def test_query_one_required_raises_typed_internal_error(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store:
        row = store.query_one_required("SELECT COUNT(*) AS n FROM plants")
        assert row["n"] == 0
        with pytest.raises(DomainError) as exc:
            store.query_one_required(
                "SELECT * FROM plants WHERE code = ?", ("NOPE",), what="plant row"
            )
        assert exc.value.code == "internal_error"
        assert "plant row" in exc.value.message


def test_savepoint_rejects_unsafe_names(tmp_path: Path) -> None:
    with Store(tmp_path / "ops.db") as store, store.transaction():
        for bad in ("row; DROP TABLE plants", "Row", "1row", "", "a b"):
            with pytest.raises(DomainError) as exc, store.savepoint(bad):
                pass
            assert exc.value.code == "schema_error"
        with store.savepoint("import_row"):
            pass


def test_second_writer_is_blocked_by_write_lock(tmp_path: Path) -> None:
    # BEGIN IMMEDIATE takes the write lock up front: a second connection
    # cannot start a write transaction until the first one commits, so
    # check-then-write rules cannot race another process.
    path = tmp_path / "ops.db"
    with Store(path) as first, Store(path) as second:
        second.execute("PRAGMA busy_timeout = 100")
        with first.transaction():
            first.execute(
                "INSERT INTO customers (code, name, created_at) VALUES (?, ?, ?)",
                ("ACME", "Acme", "2026-01-01T00:00:00Z"),
            )
            with pytest.raises(sqlite3.OperationalError), second.transaction():
                pass
        # After the first commit the second writer proceeds and sees the row.
        with second.transaction():
            rows = second.query_all("SELECT code FROM customers")
            assert [row["code"] for row in rows] == ["ACME"]


def test_list_rows_optional_filters(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    assert len(store.list_rows("plants", "code")) == 2
    rows = store.list_rows("plants", "code", {"code": "NORTH", "status": None})
    assert [row["code"] for row in rows] == ["NORTH"]
    with pytest.raises(DomainError):
        store.list_rows("plants; DROP TABLE plants", "code")
    with pytest.raises(DomainError):
        store.list_rows("plants", "code", {"code = ? OR 1=1 --": "x"})
    with pytest.raises(DomainError):
        store.list_rows("plants", "code; DROP TABLE plants")


def test_list_plant_status_filters_and_validates(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    plants.create_unit(store, ACTOR, "U1", "NORTH", "Aeration", "aeration_basin", 20000.0)
    plants.create_unit(store, ACTOR, "U2", "NORTH", "Clarifier", "secondary_clarifier", 20000.0)
    statuses = ("in_service", "out_of_service", "maintenance")
    rows = store.list_plant_status("process_units", "code", "NORTH", None, statuses)
    assert [row["code"] for row in rows] == ["U1", "U2"]
    rows = store.list_plant_status("process_units", "code", None, "in_service", statuses)
    assert len(rows) == 2
    with pytest.raises(DomainError):
        store.list_plant_status("process_units", "code", "NORTH", "bogus", statuses)


def test_insert_daily_refuses_duplicate_and_bad_identifiers(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    with store.transaction():
        store.insert_daily(
            "recycled_water",
            "recycled water day",
            "NORTH",
            "read_on",
            "2026-03-01",
            {"produced_m3": 100.0},
        )
    with pytest.raises(DomainError), store.transaction():
        store.insert_daily(
            "recycled_water",
            "recycled water day",
            "NORTH",
            "read_on",
            "2026-03-01",
            {"produced_m3": 50.0},
        )
    with pytest.raises(DomainError):
        store.insert_daily(
            "recycled_water; DROP TABLE plants",
            "day",
            "NORTH",
            "read_on",
            "2026-03-02",
            {"produced_m3": 1.0},
        )
    with pytest.raises(DomainError):
        store.insert_daily(
            "recycled_water", "day", "NORTH", "read_on", "2026-03-02", {"produced_m3 = 0 --": 1.0}
        )


def test_latest_row_picks_newest_and_validates(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    assert store.latest_row("fire_tests", "call_point_code", "CP1", "tested_on") is None
    with pytest.raises(DomainError):
        store.latest_row("fire_tests", "call_point_code; DROP", "CP1", "tested_on")
    with pytest.raises(DomainError):
        store.latest_row("not_a_table", "call_point_code", "CP1", "tested_on")


def test_daily_tables_must_exist_in_schema(store: Store) -> None:
    # A well-formed but nonexistent table name is refused by the
    # schema allowlist, not merely by identifier shape.
    with pytest.raises(DomainError):
        store.list_daily("not_a_real_table")
    with pytest.raises(DomainError):
        store.insert_daily("not_a_real_table", "day", "NORTH", "read_on", "2026-03-01", {"x": 1.0})
    with pytest.raises(DomainError):
        store.table_columns("not_a_real_table")
    assert "plant_code" in store.table_columns("recycled_water")


def test_order_by_rejects_operators_and_parentheses(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)
    for ordering in ("code = 'x'", "(code)", "code DESC; SELECT 1", "code <> 'x'"):
        with pytest.raises(DomainError):
            store.list_rows("plants", ordering)
    ranked = store.list_rows("plants", "CASE status WHEN 'active' THEN 0 ELSE 1 END, code")
    assert [row["code"] for row in ranked] == ["NORTH"]


def test_list_filter_columns_must_exist_on_the_table(store: Store) -> None:
    # A well-formed identifier that is not a column of the table is
    # refused by the schema allowlist, not merely by identifier shape.
    with pytest.raises(DomainError):
        store.list_rows("plants", "code", {"not_a_column": "x"})
    assert store.list_rows("plants", "code", {"status": None}) == []
