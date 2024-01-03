"""Flow-meter CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_flow_meter_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "flow-meter",
        "add",
        "FM1",
        "--plant",
        "NORTH",
        "Inlet meter",
        "electromagnetic",
        "--range-max-m3h",
        "2000",
    )
    checked = cli_ok(
        "flow-meter",
        "check",
        "C1",
        "FM1",
        "--checked-on",
        "2026-01-15",
        "--reference-m3h",
        "1000",
        "--meter-m3h",
        "1010",
        "--check-kind",
        "calibration",
    )
    assert checked["result"] == "pass"
    assert cli_ok("flow-meter", "show", "FM1")["latest_error_pct"] == 1.0
    assert cli_ok("flow-meter", "list", "--plant", "NORTH")
    assert cli_ok("flow-meter", "checks", "--meter", "FM1")
    code, due = cli("flow-meter", "due", "--plant", "NORTH", "--as-of", "2026-02-01")
    assert code == 0
    assert due["due"] == []
    correction = cli_ok("flow-meter", "correction", "FM1")
    assert correction["checks_used"] == 1
    code, drift = cli("flow-meter", "drift", "FM1")
    assert code == 1
    assert drift["partial"] is True
    summary = cli_ok("flow-meter", "summary", "--plant", "NORTH")
    assert summary["meters"] == 1
    corrected = cli_ok(
        "flow-meter", "corrected-total", "FM1", "--recorded-m3", "101000", "--days", "30"
    )
    assert corrected["corrected_m3"] == 100000.0
    assert cli_ok("flow-meter", "status", "FM1", "out_of_service")["status"] == "out_of_service"
