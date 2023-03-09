"""Sewer-network CLI behaviour through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint.cli import main


@pytest.fixture()
def db(tmp_path: Path) -> str:
    path = str(tmp_path / "network.db")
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


def test_catchment_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "catchment",
        "add",
        "NE",
        "--plant",
        "NORTH",
        "North East",
        "--area-ha",
        "125.5",
        "--population-equivalent",
        "42000",
    )
    assert code == 0
    assert payload["code"] == "NE"  # type: ignore[index]
    code, payload = run_json(db, capsys, "catchment", "list", "--plant", "NORTH")
    assert code == 0
    assert [row["code"] for row in payload] == ["NE"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "catchment", "status", "NE", "offline")
    assert code == 0
    assert payload["status"] == "offline"  # type: ignore[index]
    code, payload = run_json(db, capsys, "catchment", "show", "NE")
    assert code == 0
    assert payload["population_equivalent"] == 42000  # type: ignore[index]
