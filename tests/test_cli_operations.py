"""Operations CLI handlers through the real entry point.

Each command group is exercised end to end (JSON and exit codes) so
handler wiring mistakes surface here, not in production use.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint.cli import main


@pytest.fixture()
def db(tmp_path: Path) -> str:
    path = str(tmp_path / "ops.db")
    assert main(["--db", path, "--actor", "alice", "init"]) == 0
    assert (
        main(
            [
                "--db",
                path,
                "--actor",
                "alice",
                "plant",
                "add",
                "NORTH",
                "North Works",
                "--design-flow-m3d",
                "42000",
            ]
        )
        == 0
    )
    return path


def run_json(db: str, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, object]:
    code = main(["--db", db, "--actor", "alice", "--json", *args])
    return code, json.loads(capsys.readouterr().out)


def test_unit_and_asset_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "unit",
        "add",
        "AER1",
        "--plant",
        "NORTH",
        "Aeration",
        "--kind",
        "aeration_basin",
        "--capacity-m3d",
        "30000",
    )
    assert code == 0
    assert payload["status"] == "in_service"  # type: ignore[index]
    code, payload = run_json(db, capsys, "unit", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["AER1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "unit", "status", "AER1", "maintenance")
    assert payload["status"] == "maintenance"  # type: ignore[index]
    code, payload = run_json(db, capsys, "plant", "capacity", "NORTH")
    assert payload["bottleneck_m3d"] == 0  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "asset",
        "add",
        "PMP1",
        "--plant",
        "NORTH",
        "Feed pump",
        "--kind",
        "pump",
        "--unit",
        "AER1",
        "--criticality",
        "high",
        "--next-service-on",
        "2026-01-01",
    )
    assert code == 0
    code, payload = run_json(db, capsys, "asset", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["PMP1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "asset", "show", "PMP1")
    assert payload["criticality"] == "high"  # type: ignore[index]
    code, payload = run_json(db, capsys, "asset", "service-due", "--as-of", "2026-02-01")
    assert code == 1
    assert [row["code"] for row in payload] == ["PMP1"]  # type: ignore[union-attr]
    code, payload = run_json(
        db, capsys, "asset", "service", "PMP1", "--next-service-on", "2027-01-01"
    )
    assert payload["next_service_on"] == "2027-01-01"  # type: ignore[index]
    code, payload = run_json(db, capsys, "asset", "status", "PMP1", "degraded")
    assert payload["status"] == "degraded"  # type: ignore[index]
    code, payload = run_json(db, capsys, "plant", "status", "NORTH", "offline")
    assert payload["status"] == "offline"  # type: ignore[index]
