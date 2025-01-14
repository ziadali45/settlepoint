"""CCTV CLI: exits, JSON payloads, refusals, transfer and CSV."""

from __future__ import annotations

from pathlib import Path

from settlepoint import csv_export, transfer
from settlepoint.store import Store
from tests.conftest import CliRunner


def _seed_network(cli_ok: CliRunner) -> None:
    cli_ok("catchment", "add", "NE", "--plant", "NORTH", "North East", "--area-ha", "100")
    cli_ok(
        "manhole",
        "add",
        "MH1",
        "--catchment",
        "NE",
        "--depth-m",
        "3",
        "--cover-level-m",
        "55",
        "--invert-level-m",
        "52",
    )
    cli_ok(
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "NE",
        "--depth-m",
        "3",
        "--cover-level-m",
        "54",
        "--invert-level-m",
        "51",
    )
    cli_ok(
        "pipe",
        "add",
        "P1",
        "--upstream",
        "MH1",
        "--downstream",
        "MH2",
        "--diameter-mm",
        "300",
        "--length-m",
        "100",
        "--material",
        "clay",
    )


def test_cctv_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_network(cli_ok)
    codes = cli_ok("cctv", "codes")
    assert isinstance(codes, list) and len(codes) == 16
    cli_ok(
        "cctv",
        "survey-add",
        "S1",
        "--pipe",
        "P1",
        "--surveyed-on",
        "2026-01-10",
        "--surveyed-length-m",
        "100",
        "--crew",
        "crew-a",
    )
    code, defect = cli(
        "cctv",
        "defect-add",
        "D1",
        "--survey",
        "S1",
        "--defect-code",
        "BRK",
        "--chainage-m",
        "12.5",
        "--clock-position",
        "12",
    )
    assert code == 1  # severity 4
    assert isinstance(defect, dict) and defect["category"] == "structural"
    code, grade = cli("cctv", "grade", "--pipe", "P1")
    assert code == 1
    assert isinstance(grade, dict)
    assert grade["structural_grade"] == 4
    assert grade["recommendation"]["action"] == "lining"
    code, coverage = cli(
        "cctv", "coverage", "--plant", "NORTH", "--since", "2026-01-01", "--until", "2026-12-31"
    )
    assert code == 0
    assert isinstance(coverage, dict) and coverage["coverage_pct"] == 100.0
    code, payload = cli(
        "cctv", "defect-add", "D2", "--survey", "S1", "--defect-code", "ZZZ", "--chainage-m", "1"
    )
    assert code == 2
    assert isinstance(payload, dict) and payload["error"] == "invalid_input"


def test_transfer_and_csv_round_trip(cli_ok: CliRunner, db: str, tmp_path: Path) -> None:
    _seed_network(cli_ok)
    cli_ok(
        "resilience",
        "assess-add",
        "RA1",
        "--plant",
        "NORTH",
        "--assessed-on",
        "2026-01-10",
        "--consequence",
        "2",
        "--likelihood",
        "2",
    )
    cli_ok(
        "cctv",
        "survey-add",
        "S1",
        "--pipe",
        "P1",
        "--surveyed-on",
        "2026-01-10",
        "--surveyed-length-m",
        "100",
    )
    cli_ok(
        "cctv", "defect-add", "D1", "--survey", "S1", "--defect-code", "DEP", "--chainage-m", "5"
    )
    with Store(db) as store:
        bundle = transfer.export_bundle(store)
        assert len(bundle["data"]["resilience_assessments"]) == 1
        assert len(bundle["data"]["cctv_defects"]) == 1
        target = tmp_path / "defects.csv"
        result = csv_export.export_csv(store, "cctv_defects", target, plant_code="NORTH")
        assert result["rows"] == 1
        assert "NORTH,S1,P1,2026-01-10,D1,DEP,service,2,5.0" in target.read_text(encoding="utf-8")
        assessments = tmp_path / "assessments.csv"
        result = csv_export.export_csv(store, "resilience_assessments", assessments)
        assert result["rows"] == 1
    with Store(tmp_path / "imported.db") as imported:
        outcome = transfer.import_bundle(imported, "alice", bundle)
        assert outcome["partial"] is False
        assert imported.exists("resilience_assessments", "RA1")
        assert imported.exists("cctv_surveys", "S1")
        assert imported.exists("cctv_defects", "D1")
