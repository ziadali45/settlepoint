"""Permit forecast CLI: forecast, watchlist, scenario, snapshots."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.conftest import CliRunner


def _seed(cli_ok: CliRunner) -> None:
    cli_ok(
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Environment Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    cli_ok("permit", "limit-add", "PER1", "bod5", "25", "mg/L")
    cli_ok("permit", "limit-add", "PER1", "cod", "125", "mg/L")
    start = date(2026, 1, 1)
    for index in range(10):
        day = start + timedelta(days=7 * index)
        cli_ok(
            "sample",
            "add",
            f"B{index}",
            "--plant",
            "NORTH",
            "--point",
            "effluent",
            "--sampled-at",
            f"{day.isoformat()}T08:00:00Z",
            "--sampler",
            "sam",
        )
        cli_ok("sample", "result-add", f"B{index}", "bod5", str(10.0 + index), "mg/L")


def test_permit_forecast_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed(cli_ok)
    forecast = cli_ok(
        "permit-forecast", "forecast", "PER1", "--parameter", "bod5", "--as-of", "2026-03-05"
    )
    assert forecast["breach_date"] == "2026-04-16"
    assert forecast["risk_band"] == "medium"
    scenario = cli_ok(
        "permit-forecast",
        "scenario",
        "PER1",
        "--parameter",
        "bod5",
        "--load-reduction-pct",
        "20",
        "--as-of",
        "2026-03-05",
    )
    assert scenario["required_reduction_pct"] == pytest.approx(21.53, abs=0.05)
    code, watchlist = cli("permit-forecast", "watchlist", "--as-of", "2026-03-05")
    assert code == 1
    assert watchlist["entries"][0]["parameter"] == "bod5"
    snapshot = cli_ok(
        "permit-forecast",
        "snapshot-add",
        "SNAP1",
        "--permit",
        "PER1",
        "--parameter",
        "bod5",
        "--as-of",
        "2026-03-05",
    )
    assert snapshot["risk_band"] == "medium"
    snapshots = cli_ok("permit-forecast", "snapshots", "--permit", "PER1")
    assert [row["code"] for row in snapshots] == ["SNAP1"]


def test_permit_forecast_cli_refusals(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed(cli_ok)
    code, payload = cli(
        "permit-forecast", "forecast", "PER1", "--parameter", "tss", "--as-of", "2026-03-05"
    )
    assert code == 2
    assert payload["error"] == "not_found"
    code, thin = cli(
        "permit-forecast", "forecast", "PER1", "--parameter", "cod", "--as-of", "2026-03-05"
    )
    assert code == 1
    assert thin["risk_band"] == "unknown"
    assert thin["partial"] is True
