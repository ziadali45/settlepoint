"""Calibration and RDII commands through the real CLI entry point."""

from __future__ import annotations

from typing import Any

from tests.conftest import CliRunner


def seed_network(cli_ok: Any) -> None:
    cli_ok(
        "catchment",
        "add",
        "NE",
        "--plant",
        "NORTH",
        "North East",
        "--area-ha",
        "100",
        "--population-equivalent",
        "10000",
    )
    cli_ok(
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
    )
    cli_ok(
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "NE",
        "--depth-m",
        "3.4",
        "--cover-level-m",
        "51.8",
        "--invert-level-m",
        "48.4",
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
        "80",
        "--material",
        "clay",
    )


def observe(cli: CliRunner, code: str, day: str, modelled: str) -> tuple[int, Any]:
    return cli(
        "calibration",
        "record",
        code,
        "--pipe",
        "P1",
        "--on-date",
        day,
        "--method",
        "flow_survey",
        "--observed-flow-l-s",
        "100",
        "--modelled-flow-l-s",
        modelled,
    )


def test_calibration_cli_flow(cli: CliRunner, cli_ok: Any) -> None:
    seed_network(cli_ok)
    code, payload = observe(cli, "O1", "2026-03-01", "120")
    assert code == 1
    assert payload["error_pct"] == 20.0
    assert payload["within_tolerance"] is False
    assert observe(cli, "O2", "2026-03-02", "110")[0] == 0
    assert observe(cli, "O3", "2026-03-03", "110")[0] == 0
    listed = cli_ok("calibration", "list", "--pipe", "P1")
    assert [row["code"] for row in listed] == ["O3", "O2", "O1"]
    code, pipe = cli("calibration", "pipe", "P1")
    assert code == 1
    assert pipe["bias_pct"] == 13.33
    assert pipe["suggested_factor"] == 1.1
    assert pipe["recommendation"] == "adjust_roughness"
    code, cohorts = cli("calibration", "cohorts", "--catchment", "NE")
    assert code == 0
    assert cohorts["cohorts"][0]["material"] == "clay"
    code, status = cli("calibration", "catchment", "NE", "--as-of", "2026-03-10")
    assert code == 0
    assert status["status"] == "calibrated"
    code, worst = cli("calibration", "worst", "--catchment", "NE")
    assert code == 0
    assert worst["pipes"][0]["pipe_code"] == "P1"
    code, overview = cli("calibration", "overview", "--plant", "NORTH", "--as-of", "2026-03-10")
    assert code == 0
    assert overview["calibrated"] == 1
    adjusted = cli_ok(
        "calibration", "adjust", "ADJ1", "--pipe", "P1", "--effective-from", "2026-04-01"
    )
    assert adjusted["factor"] == 1.1
    assert adjusted["effective_roughness_n"] == 0.0143
    adjustments = cli_ok("calibration", "adjustments", "--pipe", "P1")
    assert [row["code"] for row in adjustments] == ["ADJ1"]


def test_calibration_cli_refusals(cli: CliRunner, cli_ok: Any) -> None:
    seed_network(cli_ok)
    code, payload = cli(
        "calibration",
        "record",
        "O1",
        "--pipe",
        "NOPE",
        "--on-date",
        "2026-03-01",
        "--method",
        "tracer",
        "--observed-flow-l-s",
        "100",
        "--modelled-flow-l-s",
        "110",
    )
    assert code == 2
    assert payload["error"] == "not_found"
    code, payload = cli("calibration", "pipe", "NOPE")
    assert code == 2
    assert payload["error"] == "not_found"
    code, status = cli("calibration", "catchment", "NE", "--as-of", "2026-03-10")
    assert code == 1
    assert status["status"] == "uncalibrated"
    code, payload = cli(
        "calibration", "adjust", "ADJ1", "--pipe", "P1", "--effective-from", "2026-04-01"
    )
    assert code == 2
    assert payload["error"] == "conflict"
