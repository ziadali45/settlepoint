"""Transfer edge paths: malformed bundles, backup and restore failures."""

from __future__ import annotations

import shutil
import sqlite3
import sys
from pathlib import Path

import pytest

from settlepoint import plants, transfer_backup, transfer_import
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _corrupt_freelist_header(path: Path) -> None:
    # Point the freelist head at page 5 with a bogus leaf count: the
    # file still opens, but integrity_check reports the damage
    # instead of returning "ok".
    data = bytearray(path.read_bytes())
    data[32:36] = (5).to_bytes(4, "big")
    data[36:40] = (2).to_bytes(4, "big")
    path.write_bytes(data)


def test_import_bundle_must_be_object_and_rows_complete(tmp_path: Path) -> None:
    with Store(tmp_path / "b.db") as target:
        with pytest.raises(DomainError) as exc:
            transfer_import.import_bundle(target, ACTOR, ["not", "a", "bundle"])
        assert exc.value.code == "invalid_input"
        assert exc.value.message == "bundle: must be a JSON object"
        # A row missing columns is a reported partial failure, and
        # the missing fields are named in schema order.
        result = transfer_import.import_bundle(
            target,
            ACTOR,
            {
                "format": "settlepoint-export",
                "format_version": 1,
                "data": {"plants": [{"code": "NORTH"}]},
            },
        )
        assert result["partial"] is True
        assert result["failure_count"] == 1
        assert result["imported"]["plants"] == 0
        assert result["failures"] == [
            {
                "table": "plants",
                "row": 0,
                "error": "plants: missing fields: name, design_flow_m3d, status, created_at",
            }
        ]


def test_read_import_missing_and_malformed_file(tmp_path: Path) -> None:
    with Store(tmp_path / "b.db") as target:
        with pytest.raises(DomainError) as exc:
            transfer_import.read_import(target, ACTOR, tmp_path / "missing.json")
        assert exc.value.code == "not_found"
        assert exc.value.message == f"import file {tmp_path / 'missing.json'} does not exist"
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        with pytest.raises(DomainError) as exc:
            transfer_import.read_import(target, ACTOR, broken)
        assert exc.value.code == "invalid_input"
        assert exc.value.message.startswith("bundle: not valid JSON:")


def test_backup_refuses_memory_and_live_destination(tmp_path: Path) -> None:
    with Store(":memory:") as memory:
        with pytest.raises(DomainError) as exc:
            transfer_backup.backup_database(memory, tmp_path / "backup.db")
        assert exc.value.message == "db: cannot back up an in-memory database"
    with Store(tmp_path / "a.db") as source:
        with pytest.raises(DomainError) as exc:
            transfer_backup.backup_database(source, tmp_path / "a.db")
        assert exc.value.code == "invalid_input"
        assert exc.value.message == "destination: must differ from the live database"


def test_backup_integrity_failure_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        real_backup = source.backup_to

        def corrupting_backup(destination: str | Path) -> None:
            real_backup(destination)
            _corrupt_freelist_header(Path(destination))

        monkeypatch.setattr(source, "backup_to", corrupting_backup)
        with pytest.raises(DomainError) as exc:
            transfer_backup.backup_database(source, tmp_path / "backup.db")
        assert exc.value.code == "backup_failed"
        assert exc.value.message.startswith("backup integrity check:")


def test_restore_rejects_foreign_and_damaged_databases(tmp_path: Path) -> None:
    foreign = tmp_path / "foreign.db"
    conn = sqlite3.connect(foreign)
    conn.execute("CREATE TABLE widgets (code TEXT)")
    conn.commit()
    conn.close()
    with pytest.raises(DomainError) as exc:
        transfer_backup.restore_database(foreign, tmp_path / "out.db")
    assert exc.value.code == "invalid_input"
    assert exc.value.message == "source: not a Settlepoint database"
    backup = tmp_path / "backup.db"
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        transfer_backup.backup_database(source, backup)
    _corrupt_freelist_header(backup)
    with pytest.raises(DomainError) as exc:
        transfer_backup.restore_database(backup, tmp_path / "out.db")
    assert exc.value.code == "invalid_input"
    assert exc.value.message.startswith("source: integrity check failed:")


def test_restore_onto_directory_cleans_up_temp_file(tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    with Store(tmp_path / "a.db") as source:
        plants.create_plant(source, ACTOR, "NORTH", "North Works", 42000.0)
        transfer_backup.backup_database(source, backup)
    destination = tmp_path / "occupied"
    destination.mkdir()
    _dir_error = PermissionError if sys.platform == "win32" else IsADirectoryError
    with pytest.raises(_dir_error):
        transfer_backup.restore_database(backup, destination)
    # The beside-the-destination temp copy must not be left behind.
    assert list(tmp_path.glob(".restore-*.tmp")) == []
    assert destination.is_dir()
    shutil.rmtree(destination)
