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
    code, methods = cli("calibration", "methods", "--catchment", "NE")
    assert code == 0
    assert methods["methods"][0]["method"] == "flow_survey"
    assert methods["methods"][0]["observations"] == 3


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


def record_rdii(cli_ok: Any, day: str, flow: str, rain: str) -> Any:
    return cli_ok(
        "rdii",
        "record",
        "--catchment",
        "NE",
        "--on-date",
        day,
        "--flow-m3",
        flow,
        "--rainfall-mm",
        rain,
    )


def test_rdii_cli_flow(cli: CliRunner, cli_ok: Any) -> None:
    seed_network(cli_ok)
    for day in range(1, 10):
        record_rdii(cli_ok, f"2026-01-{day:02d}", "1800", "0")
    wet = record_rdii(cli_ok, "2026-01-10", "2600", "10")
    assert wet["day_type"] == "wet"
    record_rdii(cli_ok, "2026-01-11", "3400", "20")
    record_rdii(cli_ok, "2026-01-12", "2200", "0")
    listed = cli_ok("rdii", "list", "--catchment", "NE", "--since", "2026-01-10")
    assert [row["excess_m3"] for row in listed] == [800.0, 1600.0, 400.0]
    code, baseline = cli("rdii", "baseline", "--catchment", "NE")
    assert code == 0
    assert baseline["baseline_m3d"] == 1800.0
    assert baseline["base_infiltration_m3d"] == 300.0
    code, events = cli("rdii", "events", "--catchment", "NE")
    assert code == 0
    assert events["events"][0]["r_value"] == 0.0933
    assert events["events"][0]["rdii_volume_m3"] == 2800.0
    code, summary = cli("rdii", "summary", "--catchment", "NE")
    assert code == 1
    assert summary["rehabilitation_priority"] == "high"
    assert summary["rehabilitation_flag"] is True
    code, seasonal = cli("rdii", "seasonal", "--catchment", "NE")
    assert code == 0
    assert seasonal["seasons"][0]["season"] == "winter"
    assert seasonal["seasons"][0]["seasonal_r_value"] == 0.08
    code, ranked = cli("rdii", "rank", "--plant", "NORTH")
    assert code == 1
    assert ranked["highest_r_catchment"] == "NE"
    assert ranked["rehabilitation_candidates"] == ["NE"]
    code, response = cli("rdii", "response", "--catchment", "NE")
    assert code == 1
    assert response["bands"][0]["band"] == "large"
    assert response["bands"][0]["r_value"] == 0.0933


def test_rdii_cli_refusals_and_partial(cli: CliRunner, cli_ok: Any) -> None:
    seed_network(cli_ok)
    code, payload = cli(
        "rdii",
        "record",
        "--catchment",
        "NOPE",
        "--on-date",
        "2026-01-10",
        "--flow-m3",
        "1800",
        "--rainfall-mm",
        "0",
    )
    assert code == 2
    assert payload["error"] == "not_found"
    record_rdii(cli_ok, "2026-01-10", "3000", "25")
    code, payload = cli(
        "rdii",
        "record",
        "--catchment",
        "NE",
        "--on-date",
        "2026-01-10",
        "--flow-m3",
        "3000",
        "--rainfall-mm",
        "25",
    )
    assert code == 2
    assert payload["error"] == "duplicate"
    code, events = cli("rdii", "events", "--catchment", "NE")
    assert code == 1
    assert events["reason"] == "no_dry_baseline"
    code, baseline = cli("rdii", "baseline", "--catchment", "NE")
    assert code == 1
    assert baseline["partial"] is True
