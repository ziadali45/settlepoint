"""Outfall CLI: exits, JSON payloads, CSV, transfer and roles."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint import csv_export, transfer
from settlepoint.permissions import required_role
from settlepoint.store import Store
from tests.conftest import CliRunner

ADD = (
    "outfall add OF1 --plant NORTH --name NorthSea --receiving-water NorthSea"
    " --water-kind sea --consent-ref EPR/2026/001 --diffuser-ports 40"
    " --port-diameter-mm 150 --depth-m 18 --min-dilution-factor 100"
    " --min-port-availability-pct 80 --inspection-interval-days 180"
)


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def _seed(cli_ok: CliRunner) -> None:
    _ok(cli_ok, ADD)
    _ok(
        cli_ok,
        "outfall inspection-add INSP1 --outfall OF1 --inspected-on 2026-03-01"
        " --method rov --inspector DiveCo --ports-inspected 40 --ports-blocked 4",
    )
    _ok(
        cli_ok,
        "outfall plume-add PL1 --outfall OF1 --observed-on 2026-03-10"
        " --tide-state ebb --method dye_tracer --measured-dilution 150",
    )


def test_outfall_cli_round_trip(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    assert _ok(cli_ok, "outfall list --plant NORTH")[0]["code"] == "OF1"
    assert _ok(cli_ok, "outfall show OF1")["consent_ref"] == "EPR/2026/001"
    assert _ok(cli_ok, "outfall inspection-show INSP1")["port_availability_pct"] == 90.0
    assert _ok(cli_ok, "outfall inspection-list --outfall OF1")
    code, partial = _run(
        cli,
        "outfall inspection-add INSP2 --outfall OF1 --inspected-on 2026-04-01"
        " --method diver --inspector DiveCo --ports-inspected 20 --ports-blocked 0",
    )
    assert code == 1
    assert partial["partial"] is True
    assert _ok(cli_ok, "outfall plume-show PL1")["dilution_ratio_to_consent"] == 1.5
    code, breach = _run(
        cli,
        "outfall plume-add PL2 --outfall OF1 --observed-on 2026-05-10"
        " --tide-state slack --method drogue --measured-dilution 60",
    )
    assert code == 1
    assert breach["compliant"] is False
    assert _ok(cli_ok, "outfall plume-list --tide-state slack")[0]["code"] == "PL2"
    assert _ok(cli_ok, "outfall compliance OF1 --as-of 2026-03-31")["compliant"] is True
    code, verdict = _run(cli, "outfall compliance OF1 --as-of 2026-05-31")
    assert code == 1
    assert verdict["compliant"] is False


def test_outfall_cli_campaigns_tide_and_reports(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    _ok(
        cli_ok,
        "outfall campaign-add CAMP1 --outfall OF1 --name SpringClean --kind cleaning"
        " --owner marine-team --starts-on 2026-04-01 --ends-on 2026-04-30",
    )
    _ok(
        cli_ok,
        "outfall task-add TASK1 --campaign CAMP1 --title JetPorts"
        " --owner dive-co --due-on 2026-04-10",
    )
    assert _ok(cli_ok, "outfall task-list --campaign CAMP1")[0]["code"] == "TASK1"
    _ok(cli_ok, "outfall campaign-status CAMP1 active")
    code, _payload = _run(cli, "outfall campaign-status CAMP1 complete")
    assert code == 2
    done = _ok(cli_ok, "outfall task-status TASK1 complete --completed-on 2026-04-09")
    assert done["completed_on"] == "2026-04-09"
    finished = _ok(cli_ok, "outfall campaign-status CAMP1 complete")
    assert finished["task_completion_pct"] == 100.0
    assert _ok(cli_ok, "outfall campaign-list --plant NORTH")
    assert _ok(cli_ok, "outfall campaign-show CAMP1")["open_tasks"] == 0
    window = _ok(
        cli_ok,
        "outfall tide-add TW1 --outfall OF1 --opens-at 2026-03-05T02:00:00Z"
        " --closes-at 2026-03-05T08:00:00Z --tide-state ebb --planned-volume-m3 6000",
    )
    assert window["planned_rate_m3_h"] == 1000.0
    completed = _ok(cli_ok, "outfall tide-status TW1 complete --actual-volume-m3 5400")
    assert completed["utilisation_pct"] == 90.0
    assert _ok(cli_ok, "outfall tide-list --outfall OF1")
    assert _ok(cli_ok, "outfall tide-show TW1")["status"] == "complete"
    summary = _ok(cli_ok, "outfall summary --plant NORTH --since 2026-03-01 --until 2026-03-31")
    assert summary["mean_dilution_ratio"] == 1.5
    assert _ok(cli_ok, "outfall trend --plant NORTH")["months"]
    compared = _ok(cli_ok, "outfall compare --since 2026-03-01 --until 2026-03-31")
    assert compared["best_plant"] == "NORTH"
    code, due = _run(cli, "outfall due --plant NORTH --as-of 2026-08-01")
    assert code == 1
    assert due["due"][0]["code"] == "OF1"
    code, watch = _run(cli, "outfall watchlist --as-of 2026-09-15")
    assert code == 1
    assert watch["outfalls"][0]["reasons"] == ["inspection_overdue"]
    restated = _ok(
        cli_ok,
        "outfall consent OF1 --consent-ref EPR/2026/002 --min-dilution-factor 120"
        " --min-port-availability-pct 85",
    )
    assert restated["min_dilution_factor"] == 120.0
    code, standby = _run(cli, "outfall status OF1 standby")
    assert code == 1
    assert standby["status"] == "standby"


def test_outfall_roles_csv_and_transfer(cli_ok: CliRunner, db: str, tmp_path: Path) -> None:
    _seed(cli_ok)
    assert required_role("outfall_show") == "viewer"
    assert required_role("outfall_compliance") == "viewer"
    assert required_role("outfall_inspection_add") == "operator"
    assert required_role("outfall_status") == "supervisor"
    assert required_role("outfall_consent") == "supervisor"
    assert required_role("outfall_campaign_status") == "supervisor"
    with Store(db) as store:
        for dataset, rows in (
            ("diffuser_inspections", 1),
            ("plume_observations", 1),
            ("tide_discharge_windows", 0),
        ):
            result = csv_export.export_csv(
                store, dataset, tmp_path / f"{dataset}.csv", plant_code="NORTH"
            )
            assert result["rows"] == rows
        bundle = transfer.export_bundle(store)
    assert bundle["schema_version"] == 100
    assert bundle["data"]["outfalls"][0]["code"] == "OF1"
    assert bundle["data"]["diffuser_inspections"][0]["code"] == "INSP1"
    assert bundle["data"]["plume_observations"][0]["code"] == "PL1"
