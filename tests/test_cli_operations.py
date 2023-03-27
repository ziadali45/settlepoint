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


def test_permit_sample_and_removal_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    assert code == 0
    code, payload = run_json(db, capsys, "permit", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["PER1"]  # type: ignore[union-attr]
    run_json(db, capsys, "permit", "limit-add", "PER1", "bod5", "25", "mg/L")
    code, payload = run_json(db, capsys, "permit", "limits", "PER1")
    assert payload[0]["limit_value"] == 25  # type: ignore[index]
    code, payload = run_json(db, capsys, "permit", "status", "PER1", "suspended")
    assert payload["status"] == "suspended"  # type: ignore[index]
    run_json(db, capsys, "permit", "status", "PER1", "active")
    run_json(
        db,
        capsys,
        "sample",
        "add",
        "S-IN",
        "--plant",
        "NORTH",
        "--point",
        "influent",
        "--sampled-at",
        "2026-03-01T08:00:00Z",
        "--sampler",
        "sam",
    )
    run_json(db, capsys, "sample", "result-add", "S-IN", "bod5", "200", "mg/L")
    run_json(
        db,
        capsys,
        "sample",
        "add",
        "S-OUT",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-01T09:00:00Z",
        "--sampler",
        "sam",
    )
    run_json(db, capsys, "sample", "result-add", "S-OUT", "bod5", "10", "mg/L")
    code, payload = run_json(db, capsys, "sample", "list", "--plant", "NORTH")
    assert len(payload) == 2  # type: ignore[arg-type]
    code, payload = run_json(db, capsys, "sample", "results", "S-OUT")
    assert payload[0]["value"] == 10  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "removal",
        "--plant",
        "NORTH",
        "--parameter",
        "bod5",
        "--on-date",
        "2026-03-01",
    )
    assert code == 0
    assert payload["removal_pct"] == 95.0  # type: ignore[index]


def test_chemical_and_stock_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    capsys.readouterr()
    code, payload = run_json(
        db,
        capsys,
        "chemical",
        "add",
        "FECL3",
        "Ferric chloride",
        "--unit",
        "kg",
        "--reorder-level",
        "100",
        "--unit-cost",
        "0.80",
    )
    assert code == 0
    assert payload["unit_cost_cents"] == 80  # type: ignore[index]
    code, payload = run_json(db, capsys, "chemical", "list")
    assert [row["code"] for row in payload] == ["FECL3"]  # type: ignore[union-attr]
    run_json(db, capsys, "stock", "receive", "--plant", "NORTH", "--chemical", "FECL3", "500")
    code, payload = run_json(
        db, capsys, "stock", "dose", "--plant", "NORTH", "--chemical", "FECL3", "450"
    )
    assert payload["quantity"] == 50  # type: ignore[index]
    code, payload = run_json(db, capsys, "stock", "list", "--plant", "NORTH")
    assert payload[0]["quantity"] == 50  # type: ignore[index]
    code, payload = run_json(db, capsys, "stock", "reorder", "--plant", "NORTH")
    assert code == 1
    assert [row["chemical_code"] for row in payload] == ["FECL3"]  # type: ignore[union-attr]
    code, payload = run_json(
        db,
        capsys,
        "stock",
        "adjust",
        "--plant",
        "NORTH",
        "--chemical",
        "FECL3",
        "10",
        "--reason",
        "adjustment",
    )
    assert payload["quantity"] == 60  # type: ignore[index]
    code, payload = run_json(db, capsys, "stock", "movements", "--plant", "NORTH")
    assert len(payload) == 3  # type: ignore[arg-type]
