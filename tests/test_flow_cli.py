"""Drought and CSO CLI: JSON payloads, text mode and exit codes."""

from __future__ import annotations

from pathlib import Path

import pytest

from settlepoint.cli import main
from tests.conftest import CliRunner


def seed_catchment(cli_ok: CliRunner) -> None:
    cli_ok(
        "catchment",
        "add",
        "NE",
        "North East",
        "--plant",
        "NORTH",
        "--area-ha",
        "100",
        "--population-equivalent",
        "10000",
    )


def seed_drought(cli_ok: CliRunner) -> None:
    seed_catchment(cli_ok)
    cli_ok(
        "drought",
        "plan-add",
        "DRY-NE",
        "--catchment",
        "NE",
        "--normal-flow-m3d",
        "2000",
        "--watch-flow-m3d",
        "1500",
        "--restriction-flow-m3d",
        "1000",
        "--severe-flow-m3d",
        "600",
        "--trunk-diameter-mm",
        "200",
        "--min-velocity-ms",
        "0.6",
    )


def test_drought_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_drought(cli_ok)
    code, shown = cli("drought", "plan-show", "DRY-NE")
    assert code == 1
    assert shown["partial"] is True
    assert cli_ok("drought", "plans", "--catchment", "NE")[0]["code"] == "DRY-NE"
    observed = cli_ok(
        "drought",
        "observe",
        "O1",
        "--plan",
        "DRY-NE",
        "--on-date",
        "2026-07-01",
        "--flow-m3d",
        "1800",
    )
    assert observed["implied_stage"] == "normal"
    code, severe = cli(
        "drought",
        "observe",
        "O2",
        "--plan",
        "DRY-NE",
        "--on-date",
        "2026-07-02",
        "--flow-m3d",
        "500",
        "--temperature-c",
        "24",
    )
    assert code == 1
    assert severe["problems"] == ["sediment_deposition", "septicity_odour"]
    code, assessed = cli("drought", "assess", "--plan", "DRY-NE")
    assert code == 1
    assert assessed["recommendation"] == "escalate"
    assert assessed["recommended_stage"] == "severe"
    staged = cli_ok(
        "drought",
        "stage-set",
        "S1",
        "--plan",
        "DRY-NE",
        "--stage",
        "severe",
        "--on-date",
        "2026-07-02",
        "--reason",
        "flow collapsed",
    )
    assert staged["current_stage"] == "severe"
    history = cli_ok("drought", "stage-history", "--plan", "DRY-NE")
    assert history[0]["to_stage"] == "severe"
    code, observations = cli("drought", "observations", "--plan", "DRY-NE")
    assert code == 1
    assert [row["code"] for row in observations] == ["O1", "O2"]
    code, balance = cli("drought", "water-balance", "--plan", "DRY-NE")
    assert code == 1
    assert balance["classification"] == "exfiltration_or_under_registration"
    code, summary = cli("drought", "summary", "--plan", "DRY-NE")
    assert code == 1
    assert summary["high_odour_days"] == 1
    trend = cli_ok("drought", "trend", "--plan", "DRY-NE")
    assert trend["months"][0]["month"] == "2026-07"
    compared = cli_ok("drought", "compare", "--since", "2026-07-01", "--until", "2026-07-31")
    assert compared["driest_plan"] == "DRY-NE"
    suspended = cli_ok("drought", "plan-status", "DRY-NE", "suspended")
    assert suspended["status"] == "suspended"


def seed_cso(cli_ok: CliRunner) -> None:
    seed_catchment(cli_ok)
    cli_ok(
        "cso",
        "profile-add",
        "CSO-NE",
        "--catchment",
        "NE",
        "--pass-forward-m3h",
        "500",
        "--dry-weather-flow-m3h",
        "100",
        "--storage-m3",
        "1000",
        "--runoff-coefficient",
        "0.5",
        "--consent-spills-per-year",
        "3",
        "--receiving-water",
        "River North",
    )


def test_cso_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_cso(cli_ok)
    code, shown = cli("cso", "profile-show", "CSO-NE")
    assert code == 1
    assert shown["partial"] is True
    assert cli_ok("cso", "profiles")[0]["code"] == "CSO-NE"
    calm = cli_ok(
        "cso", "assess", "--profile", "CSO-NE", "--rainfall-mm", "5", "--duration-hours", "6"
    )
    assert calm["severity_band"] == "moderate"
    code, storm = cli(
        "cso", "assess", "--profile", "CSO-NE", "--rainfall-mm", "20", "--duration-hours", "6"
    )
    assert code == 1
    assert storm["predicted_spill_m3"] == 6600.0
    code, forecast = cli(
        "cso",
        "forecast-add",
        "F1",
        "--profile",
        "CSO-NE",
        "--issued-at",
        "2026-07-01T00:00:00Z",
        "--starts-at",
        "2026-07-01T06:00:00Z",
        "--rainfall-mm",
        "20",
        "--duration-hours",
        "6",
    )
    assert code == 1
    assert forecast["severity_band"] == "severe"
    assert cli_ok("cso", "forecast-show", "F1")["lead_hours"] == 6.0
    assert cli_ok("cso", "forecasts", "--status", "issued")[0]["code"] == "F1"
    verified = cli_ok(
        "cso",
        "verify",
        "F1",
        "--verified-at",
        "2026-07-02T00:00:00Z",
        "--actual-spill-m3",
        "6000",
        "--actual-duration-hours",
        "2.5",
    )
    assert verified["outcome"] == "hit"
    code, watch = cli("cso", "watchlist", "--rainfall-mm", "20", "--duration-hours", "6")
    assert code == 1
    assert watch["highest_risk_profile"] == "CSO-NE"
    code, scenario = cli(
        "cso",
        "scenario",
        "--profile",
        "CSO-NE",
        "--rainfall-mm",
        "20",
        "--duration-hours",
        "6",
        "--extra-storage-m3",
        "6600",
    )
    assert code == 1
    assert scenario["avoids_spill"] is True
    assert scenario["scenario"]["spill_probability_pct"] == 50.0
    code, accuracy = cli("cso", "accuracy", "--profile", "CSO-NE")
    assert code == 1
    assert accuracy["verified_forecasts"] == 1
    summary = cli_ok("cso", "summary", "--profile", "CSO-NE", "--year", "2026")
    assert summary["consent_headroom_spills"] == 3
    suspended = cli_ok("cso", "profile-status", "CSO-NE", "suspended")
    assert suspended["status"] == "suspended"


def test_flow_cli_refusals(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_drought(cli_ok)
    code, payload = cli("drought", "assess", "--plan", "NOWHERE")
    assert code == 2
    assert payload["error"] == "not_found"
    code, payload = cli(
        "drought",
        "observe",
        "O1",
        "--plan",
        "DRY-NE",
        "--on-date",
        "2026-07-01",
        "--flow-m3d",
        "-5",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    code, payload = cli(
        "cso", "assess", "--profile", "NOWHERE", "--rainfall-mm", "5", "--duration-hours", "6"
    )
    assert code == 2
    assert payload["error"] == "not_found"
    code, payload = cli("cso", "verify", "F1", "--verified-at", "2026-07-02T00:00:00Z")
    assert code == 2
    assert payload["error"] == "invalid_input"


def test_flow_cli_text_and_csv(db: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["--db", db, "--actor", "alice"]
    assert (
        main(
            [
                *argv,
                "catchment",
                "add",
                "NE",
                "North East",
                "--plant",
                "NORTH",
                "--area-ha",
                "100",
                "--population-equivalent",
                "10000",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *argv,
                "drought",
                "plan-add",
                "DRY-NE",
                "--catchment",
                "NE",
                "--normal-flow-m3d",
                "2000",
                "--watch-flow-m3d",
                "1500",
                "--restriction-flow-m3d",
                "1000",
                "--severe-flow-m3d",
                "600",
                "--trunk-diameter-mm",
                "200",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *argv,
                "drought",
                "observe",
                "O1",
                "--plan",
                "DRY-NE",
                "--on-date",
                "2026-07-01",
                "--flow-m3d",
                "1800",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *argv,
                "cso",
                "profile-add",
                "CSO-NE",
                "--catchment",
                "NE",
                "--pass-forward-m3h",
                "500",
                "--dry-weather-flow-m3h",
                "100",
                "--storage-m3",
                "1000",
                "--runoff-coefficient",
                "0.5",
                "--consent-spills-per-year",
                "3",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                *argv,
                "cso",
                "forecast-add",
                "F1",
                "--profile",
                "CSO-NE",
                "--issued-at",
                "2026-07-01T00:00:00Z",
                "--starts-at",
                "2026-07-01T06:00:00Z",
                "--rainfall-mm",
                "5",
                "--duration-hours",
                "6",
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["--db", db, "drought", "plans"]) == 0
    assert "DRY-NE" in capsys.readouterr().out
    assert main(["--db", db, "cso", "profiles"]) == 0
    assert "CSO-NE" in capsys.readouterr().out
    drought_csv = tmp_path / "drought.csv"
    assert (
        main([*argv, "export-csv", "drought_observations", str(drought_csv), "--plant", "NORTH"])
        == 0
    )
    lines = drought_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("plant_code,catchment_code,plan_code,code")
    assert "NORTH,NE,DRY-NE,O1,2026-07-01,1800.0" in lines[1]
