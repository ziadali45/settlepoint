"""Administration CLI handlers through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint.cli import main


@pytest.fixture()
def db(tmp_path: Path) -> str:
    path = str(tmp_path / "admin.db")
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


def test_work_order_and_incident_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "work-order",
        "add",
        "WO1",
        "--plant",
        "NORTH",
        "Inspect screens",
        "--priority",
        "high",
        "--due-on",
        "2026-01-01",
        "--assignee",
        "bob",
    )
    assert code == 0
    assert payload["status"] == "open"  # type: ignore[index]
    code, payload = run_json(db, capsys, "work-order", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["WO1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "work-order", "overdue", "--as-of", "2026-02-01")
    assert code == 1
    assert [row["code"] for row in payload] == ["WO1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "work-order", "transition", "WO1", "in_progress")
    assert payload["status"] == "in_progress"  # type: ignore[index]
    code, payload = run_json(
        db, capsys, "work-order", "transition", "WO1", "completed", "--cost", "125.50"
    )
    assert payload["cost_cents"] == 12550  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "incident",
        "add",
        "INC1",
        "--plant",
        "NORTH",
        "Foam overflow",
        "--severity",
        "major",
        "--description",
        "Foam on clarifier",
    )
    assert code == 0
    code, payload = run_json(db, capsys, "incident", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["INC1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "incident", "transition", "INC1", "contained")
    assert payload["status"] == "contained"  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "incident",
        "transition",
        "INC1",
        "closed",
        "--resolution",
        "Dosed antifoam",
    )
    assert payload["status"] == "closed"  # type: ignore[index]
    assert payload["resolution"] == "Dosed antifoam"  # type: ignore[index]


def test_operator_and_shift_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db, capsys, "operator", "add", "OP1", "Olga Operator", "--licence-level", "senior"
    )
    assert code == 0
    assert payload["active"] == 1  # type: ignore[index]
    code, payload = run_json(db, capsys, "operator", "list", "--active-only")
    assert [row["code"] for row in payload] == ["OP1"]  # type: ignore[union-attr]
    code, payload = run_json(
        db,
        capsys,
        "shift",
        "add",
        "SH1",
        "--plant",
        "NORTH",
        "--operator",
        "OP1",
        "--starts-at",
        "2026-03-01T06:00:00Z",
        "--ends-at",
        "2026-03-01T14:00:00Z",
        "--role",
        "senior_operator",
    )
    assert code == 0
    code, payload = run_json(db, capsys, "shift", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["SH1"]  # type: ignore[union-attr]
    code, payload = run_json(
        db, capsys, "shift", "coverage", "--plant", "NORTH", "--on-date", "2026-03-01"
    )
    assert code == 0
    assert payload["total_shifts"] == 1  # type: ignore[index]
    code, payload = run_json(
        db, capsys, "shift", "coverage", "--plant", "NORTH", "--on-date", "2026-03-02"
    )
    assert code == 1
    assert payload["total_shifts"] == 0  # type: ignore[index]
    code, payload = run_json(db, capsys, "operator", "deactivate", "OP1")
    assert payload["active"] == 0  # type: ignore[index]
    code, payload = run_json(db, capsys, "operator", "activate", "OP1")
    assert payload["active"] == 1  # type: ignore[index]
