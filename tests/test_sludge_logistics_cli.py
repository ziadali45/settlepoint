"""Sludge logistics CLI: JSON payloads, exit codes 0, 1 and 2, CSV."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint import (
    csv_export,
    sludge,
    sludge_logistics,
    sludge_logistics_runs,
    sludge_routes,
    transfer,
)
from settlepoint.cli import main
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner
from tests.test_sludge_logistics import seed_run


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def test_sludge_logistics_cli(cli_ok: CliRunner, cli: CliRunner, db: str) -> None:
    _ok(
        cli_ok,
        "sludge-logistics storage-add SILO1 --plant NORTH --name Silo"
        " --kind silo --capacity-wet-tonnes 100",
    )
    _ok(
        cli_ok,
        "sludge-logistics level-record L1 --storage SILO1 --read-on 2026-03-01"
        " --level-wet-tonnes 90",
    )
    code, shown = _run(cli, "sludge-logistics storage-show SILO1")
    assert code == 1  # 90% full is a negative answer
    assert shown["fill_pct"] == 90.0
    code, forecast = _run(cli, "sludge-logistics storage-forecast --plant NORTH --as-of 2026-03-01")
    assert code == 1
    assert forecast["partial"] is True
    _ok(
        cli_ok,
        "sludge-logistics vehicle-add V1 --plant NORTH --name Truck"
        " --capacity-wet-tonnes 20 --min-dry-solids-pct 10 --max-dry-solids-pct 40"
        " --fixed-per-load 10.00 --cost-per-km 1.50 --co2-kg-per-km 0.8"
        " --max-loads-per-day 2",
    )
    _ok(
        cli_ok,
        "sludge-route outlet-add LAND --plant NORTH Land land_application"
        " --distance-km 10 --weekly-capacity-wet-tonnes 15 --gate-fee 40.00"
        " --haul-rate 0.50 --min-dry-solids-pct 15 --max-dry-solids-pct 40",
    )
    _ok(
        cli_ok,
        "sludge add B1 --plant NORTH --produced-on 2026-02-25 --wet-tonnes 40 --dry-solids-pct 25",
    )
    _ok(cli_ok, "sludge transition B1 dewatered")
    _ok(cli_ok, "sludge-logistics run-create RUN1 --week-start 2026-03-02 --plant NORTH")
    code, built = _run(cli, "sludge-logistics run-build RUN1")
    assert code == 1  # 25 wet tonnes cannot be placed
    assert built["assigned_wet_tonnes"] == 15.0
    assert built["unassigned_wet_tonnes"] == 25.0
    code, frozen = _run(cli, "sludge-logistics run-freeze RUN1")
    assert code == 1
    assert frozen["status"] == "frozen"
    assignment = built["assignment_rows"][0]["code"]
    delivered = _ok(
        cli_ok,
        f"sludge-logistics delivery-record --assignment {assignment}"
        " --actual-wet-tonnes 14 --actual-cost 700.00 --delivered-on 2026-03-02",
    )
    assert delivered["actual_cost_cents"] == 70000
    code, variance = _run(cli, "sludge-logistics run-variance --run RUN1")
    assert code == 1
    assert variance["delivered"] == 1
    code, watch = _run(cli, "sludge-logistics watchlist --as-of 2026-03-02")
    assert code == 1
    assert watch["storage_near_full"] == 1
    assert watch["outlet_shortfalls"] == 1
    code, summary = _run(
        cli, "sludge-logistics summary --plant NORTH --since 2026-03-02 --until 2026-03-08"
    )
    assert code == 1
    assert summary["unassigned_wet_tonnes"] == 25.0
    _ok(cli_ok, "sludge-logistics run-create RUN3 --week-start 2026-03-09 --plant NORTH")
    cancelled = _ok(cli_ok, "sludge-logistics run-cancel RUN3")
    assert cancelled["status"] == "cancelled"
    code, error = _run(cli, "sludge-logistics run-create RUN2 --week-start 2026-03-03")
    assert code == 2
    assert error["error"] == "invalid_input"
    # Text mode exit code.
    assert main(["--db", db, "--actor", ACTOR, "sludge-logistics", "vehicle-list"]) == 0


def test_logistics_csv_and_transfer_round_trip(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    seed_run(store)
    sludge_logistics.create_storage(store, ACTOR, "SILO1", "NORTH", "Silo", "silo", 100.0)
    sludge_logistics.record_level(store, ACTOR, "L1", "SILO1", "2026-03-01", 50.0)
    levels = csv_export.export_csv(
        store, "sludge_storage_levels", tmp_path / "levels.csv", plant_code="NORTH"
    )
    assert levels["rows"] == 1
    assignments = csv_export.export_csv(
        store, "sludge_logistics_assignments", tmp_path / "assign.csv", plant_code="NORTH"
    )
    assert assignments["rows"] == 3
    assert "RUN1-L01" in (tmp_path / "assign.csv").read_text(encoding="utf-8")
    bundle = transfer.export_bundle(store)
    assert len(bundle["data"]["sludge_logistics_assignments"]) == 3
    assert len(bundle["data"]["sludge_haul_vehicles"]) == 1
    assert sludge.get_sludge_batch(store, "B1")["status"] == "dewatered"
    assert sludge_routes.get_outlet(store, "LAND")["status"] == "active"
    assert sludge_logistics_runs.get_run(store, "RUN1")["loads"] == 2
