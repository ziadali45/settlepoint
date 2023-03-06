"""Health report: integrity, schema currency, and table counts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint import health
from settlepoint.cli import main
from settlepoint.errors import DomainError
from settlepoint.store import SCHEMA_VERSION, Store
from tests.conftest import ACTOR


def test_health_report_ok(store: Store, plant: dict[str, object]) -> None:
    report = health.health_report(store)
    assert report["status"] == "ok"
    assert report["integrity"] == "ok"
    assert report["foreign_key_violations"] == 0
    assert report["schema_version"] == SCHEMA_VERSION
    assert report["checks"] == {
        "integrity": True,
        "foreign_keys": True,
        "schema_current": True,
    }
    assert report["tables"]["plants"] == 1
    assert report["tables"]["audit_log"] == 1
    assert "schema_version" not in report["tables"]
    assert report["total_rows"] == sum(report["tables"].values())
    assert report["page_count"] > 0


def test_health_detects_foreign_key_violation(store: Store) -> None:
    # Bypass the domain layer the way a corrupt restore might: disable
    # enforcement and insert an orphan row directly.
    store.execute("PRAGMA foreign_keys = OFF")
    store.execute(
        "INSERT INTO process_units (code, plant_code, name, kind, capacity_m3d, created_at)"
        " VALUES ('ORPHAN', 'GHOST', 'Orphan', 'other', 10, '2026-01-01T00:00:00Z')"
    )
    report = health.health_report(store)
    assert report["status"] == "degraded"
    assert report["foreign_key_violations"] == 1
    assert report["checks"]["foreign_keys"] is False


def test_pragma_allowlist_rejects_unknown(store: Store) -> None:
    assert store.pragma_value("journal_mode")
    with pytest.raises(DomainError) as excinfo:
        store.pragma_value("writable_schema")
    assert excinfo.value.code == "schema_error"


def test_health_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = str(tmp_path / "health.db")
    assert main(["--db", db, "--actor", ACTOR, "init"]) == 0
    capsys.readouterr()
    assert main(["--db", db, "--json", "health"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok"
    assert payload["tables"]["plants"] == 0
