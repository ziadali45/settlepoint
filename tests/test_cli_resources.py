"""Sludge and energy CLI behaviour through the real entry point."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from settlepoint.cli import main


@pytest.fixture()
def db(tmp_path: Path) -> str:
    path = str(tmp_path / "resources.db")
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


def test_sludge_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "sludge",
        "add",
        "SB1",
        "--plant",
        "NORTH",
        "--produced-on",
        "2026-03-01",
        "--wet-tonnes",
        "40",
        "--dry-solids-pct",
        "25",
    )
    assert code == 0
    assert payload["dry_tonnes"] == 10.0  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "sludge",
        "transition",
        "SB1",
        "disposed",
        "--disposal-route",
        "land_application",
        "--disposed-on",
        "2026-03-20",
        "--contractor",
        "AgriSpread",
        "--cost",
        "450.00",
    )
    assert code == 0
    assert payload["cost_cents"] == 45000  # type: ignore[index]
    code, payload = run_json(db, capsys, "sludge", "list", "--plant", "NORTH")
    assert code == 0
    assert [row["code"] for row in payload] == ["SB1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "sludge", "show", "SB1")
    assert code == 0
    assert payload["status"] == "disposed"  # type: ignore[index]
    code, payload = run_json(db, capsys, "sludge", "summary", "--plant", "NORTH")
    assert code == 0
    assert payload["cost_per_dry_tonne_cents"] == 4500  # type: ignore[index]


def test_energy_meter_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "energy",
        "meter-add",
        "ELEC1",
        "--plant",
        "NORTH",
        "Main incomer",
        "--kind",
        "electricity",
        "--tariff",
        "0.125",
    )
    assert code == 0
    assert payload["unit"] == "kWh"  # type: ignore[index]
    assert payload["tariff_usd_per_unit"] == 0.125  # type: ignore[index]
    code, payload = run_json(db, capsys, "energy", "meter-list", "--plant", "NORTH")
    assert code == 0
    assert [row["code"] for row in payload] == ["ELEC1"]  # type: ignore[union-attr]
