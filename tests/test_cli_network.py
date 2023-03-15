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


def test_manhole_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    run_json(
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
    )
    code, payload = run_json(
        db,
        capsys,
        "manhole",
        "add",
        "MH1",
        "--catchment",
        "NE",
        "--depth-m",
        "3.2",
        "--cover-level-m",
        "52.4",
        "--invert-level-m",
        "49.2",
        "--location",
        "High Street",
    )
    assert code == 0
    assert payload["computed_depth_m"] == 3.2  # type: ignore[index]
    code, payload = run_json(db, capsys, "manhole", "list", "--catchment", "NE")
    assert code == 0
    assert [row["code"] for row in payload] == ["MH1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "manhole", "status", "MH1", "blocked")
    assert code == 0
    assert payload["status"] == "blocked"  # type: ignore[index]
    # Inconsistent levels are refused with exit 2.
    code, payload = run_json(
        db,
        capsys,
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "NE",
        "--depth-m",
        "1.0",
        "--cover-level-m",
        "52.4",
        "--invert-level-m",
        "49.2",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"  # type: ignore[index]


def _seed_network(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    run_json(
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
    )
    for code, depth, cover, invert in (
        ("MH1", "3.2", "52.4", "49.2"),
        ("MH2", "3.4", "51.8", "48.4"),
    ):
        run_json(
            db,
            capsys,
            "manhole",
            "add",
            code,
            "--catchment",
            "NE",
            "--depth-m",
            depth,
            "--cover-level-m",
            cover,
            "--invert-level-m",
            invert,
        )


def test_pipe_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_network(db, capsys)
    code, payload = run_json(
        db,
        capsys,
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
        "80",
        "--material",
        "clay",
    )
    assert code == 0
    assert payload["gradient_pct"] == 1.0  # type: ignore[index]
    code, payload = run_json(db, capsys, "pipe", "list", "--catchment", "NE")
    assert code == 0
    assert [row["code"] for row in payload] == ["P1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "pipe", "show", "P1")
    assert code == 0
    assert payload["material"] == "clay"  # type: ignore[index]
    code, payload = run_json(db, capsys, "pipe", "status", "P1", "out_of_service")
    assert code == 0
    assert payload["status"] == "out_of_service"  # type: ignore[index]


def test_inspection_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_network(db, capsys)
    run_json(
        db,
        capsys,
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
        "80",
        "--material",
        "clay",
    )
    # Never inspected: due list is a negative answer.
    code, payload = run_json(db, capsys, "inspection", "due", "--as-of", "2026-06-01")
    assert code == 1
    assert [row["pipe_code"] for row in payload] == ["P1"]  # type: ignore[union-attr]
    code, payload = run_json(
        db,
        capsys,
        "inspection",
        "add",
        "I1",
        "--pipe",
        "P1",
        "--inspected-on",
        "2026-01-01",
        "--method",
        "cctv",
        "--condition-grade",
        "4",
        "--inspector",
        "sam",
        "--defects",
        "Root ingress",
    )
    assert code == 0
    assert payload["next_due_on"] == "2026-07-02"  # type: ignore[index]
    code, payload = run_json(db, capsys, "inspection", "list", "--pipe", "P1")
    assert code == 0
    assert [row["code"] for row in payload] == ["I1"]  # type: ignore[union-attr]
    code, payload = run_json(db, capsys, "inspection", "condition", "--catchment", "NE")
    assert code == 1
    assert payload["poor_condition_pipes"] == 1  # type: ignore[index]


def test_overflow_cli_round_trip(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_network(db, capsys)
    code, payload = run_json(
        db,
        capsys,
        "overflow",
        "add",
        "CSO1",
        "--catchment",
        "NE",
        "--started-at",
        "2026-03-01T02:00:00Z",
        "--cause",
        "heavy_rainfall",
        "--estimated-volume-m3",
        "120",
        "--manhole",
        "MH1",
        "--receiving-water",
        "River North",
    )
    assert code == 0
    assert payload["status"] == "open"  # type: ignore[index]
    code, payload = run_json(db, capsys, "overflow", "summary", "--catchment", "NE")
    assert code == 1
    assert payload["open_events"] == 1  # type: ignore[index]
    code, payload = run_json(
        db,
        capsys,
        "overflow",
        "transition",
        "CSO1",
        "closed",
        "--ended-at",
        "2026-03-01T05:30:00Z",
        "--estimated-volume-m3",
        "145.5",
    )
    assert code == 0
    assert payload["duration_hours"] == 3.5  # type: ignore[index]
    code, payload = run_json(db, capsys, "overflow", "list", "--status", "closed")
    assert code == 0
    assert [row["code"] for row in payload] == ["CSO1"]  # type: ignore[union-attr]


def test_report_network_cli(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    _seed_network(db, capsys)
    code, payload = run_json(db, capsys, "report", "network")
    assert code == 0
    assert payload["counts"]["catchments"] == 1  # type: ignore[index]
    assert payload["counts"]["manholes"] == 2  # type: ignore[index]
