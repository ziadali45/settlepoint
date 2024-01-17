"""Lining CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_lining_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "catchment",
        "add",
        "C1",
        "--plant",
        "NORTH",
        "North catchment",
        "--area-ha",
        "120",
        "--population-equivalent",
        "8000",
    )
    cli_ok(
        "manhole",
        "add",
        "MH1",
        "--catchment",
        "C1",
        "--depth-m",
        "3",
        "--cover-level-m",
        "100",
        "--invert-level-m",
        "97",
    )
    cli_ok(
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "C1",
        "--depth-m",
        "3.2",
        "--cover-level-m",
        "99",
        "--invert-level-m",
        "95.8",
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
        "450",
        "--length-m",
        "120",
        "--material",
        "clay",
    )
    cli_ok(
        "lining", "project-add", "LP1", "--plant", "NORTH", "High Street rehab", "--budget", "50000"
    )
    cli_ok(
        "lining",
        "run-add",
        "RUN1",
        "LP1",
        "P1",
        "cipp",
        "--length-m",
        "120",
        "--liner-diameter-mm",
        "420",
        "--cost",
        "36000",
    )
    assert cli_ok("lining", "projects", "--plant", "NORTH")
    assert cli_ok("lining", "project-show", "LP1")["budget"] == "50000.00"
    assert cli_ok("lining", "runs", "--project", "LP1")
    assert cli_ok("lining", "run-show", "RUN1")["status"] == "planned"
    cli_ok("lining", "run-advance", "RUN1", "installed", "--on-date", "2026-03-02")
    cli_ok("lining", "run-advance", "RUN1", "cured", "--on-date", "2026-03-03")
    cli_ok("lining", "run-advance", "RUN1", "tested")
    cli_ok("lining", "qa", "QA1", "RUN1", "--tested-on", "2026-03-04", "cctv", "pass")
    assert cli_ok("lining", "qa-tests", "--run", "RUN1")
    assert cli_ok("lining", "run-advance", "RUN1", "accepted")["status"] == "accepted"
    code, summary = cli("lining", "summary", "LP1")
    assert code == 0
    assert summary["accepted_pct"] == 100.0
    forecast = cli_ok("lining", "forecast", "LP1", "--metres-per-week", "40")
    assert forecast["weeks_to_finish"] == 0.0
    rehab = cli_ok("lining", "rehab-summary", "--plant", "NORTH")
    assert rehab["accepted_metres"] == 120.0
    cli_ok("lining", "project-status", "LP1", "in_progress")
    assert cli_ok("lining", "project-status", "LP1", "complete")["status"] == "complete"
