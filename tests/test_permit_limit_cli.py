"""Permit-limit CLI: term register, forecast, run, alert, verify."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from settlepoint import permissions
from settlepoint.cli import main
from tests.conftest import ACTOR, CliRunner


def _seed(cli_ok: CliRunner) -> None:
    cli_ok(
        "permit",
        "add",
        "P1",
        "--plant",
        "NORTH",
        "--authority",
        "Environment Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    term = cli_ok(
        "permit-limit",
        "term-add",
        "T1",
        "--permit",
        "P1",
        "--parameter",
        "bod5",
        "--limit-value",
        "25",
        "--unit",
        "mg/L",
        "--effective-from",
        "2026-01-01",
    )
    assert term["percentile"] == 95.0
    cli_ok("permit-limit", "term-status", "T1", "active")
    start = date(2026, 1, 1)
    for index in range(8):
        day = start + timedelta(days=7 * index)
        cli_ok(
            "sample",
            "add",
            f"OUT{index}",
            "--plant",
            "NORTH",
            "--point",
            "effluent",
            "--sampled-at",
            f"{day.isoformat()}T09:00:00Z",
            "--sampler",
            "sam",
        )
        cli_ok("sample", "result-add", f"OUT{index}", "bod5", "22.5", "mg/L")


def test_permit_limit_cli_flow(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    # Constant 22.5 against 25: ratio 0.9, alert due, exit 1.
    code, forecast = cli("permit-limit", "forecast", "--term", "T1", "--as-of", "2026-02-19")
    assert code == 1
    assert forecast["projected_value"] == pytest.approx(22.5)
    assert forecast["headroom_pct"] == pytest.approx(10.0)
    assert forecast["risk_band"] == "high"
    assert forecast["alert_needed"] is True
    code, run = cli(
        "permit-limit",
        "run-add",
        "R1",
        "--term",
        "T1",
        "--as-of",
        "2026-02-19",
        "--alert-code",
        "A1",
    )
    assert code == 1
    assert run["alert_raised"] == "A1"
    code, alerts = cli("permit-limit", "alert-list", "--status", "open")
    assert code == 1
    assert alerts[0]["level"] == "watch"
    acknowledged = cli_ok(
        "permit-limit", "alert-status", "A1", "acknowledged", "--on-date", "2026-02-20"
    )
    assert acknowledged["status"] == "acknowledged"
    code, headroom = cli("permit-limit", "headroom", "--as-of", "2026-03-01")
    assert code == 1
    assert headroom["tightest"]["term_code"] == "T1"
    summary = cli_ok("permit-limit", "register-summary", "--as-of", "2026-03-01")
    assert summary["in_force"] == 1
    terms = cli_ok("permit-limit", "term-list", "--status", "active")
    assert [row["code"] for row in terms] == ["T1"]
    shown = cli_ok("permit-limit", "run-show", "R1")
    assert shown["method"] == "log_trend_residual"


def test_permit_limit_cli_verify_and_accuracy(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    code, _run = cli("permit-limit", "run-add", "R1", "--term", "T1", "--as-of", "2026-02-19")
    assert code == 1
    for index, value in enumerate((20.0, 22.5, 25.0)):
        day = date(2026, 2, 26) + timedelta(days=7 * index)
        cli_ok(
            "sample",
            "add",
            f"ACT{index}",
            "--plant",
            "NORTH",
            "--point",
            "effluent",
            "--sampled-at",
            f"{day.isoformat()}T09:00:00Z",
            "--sampler",
            "sam",
        )
        cli_ok("sample", "result-add", f"ACT{index}", "bod5", str(value), "mg/L")
    # Actual p95 of 20, 22.5, 25 is 24.75; error 2.25/22.5 = +10%.
    verified = cli_ok("permit-limit", "verify", "V1", "--run", "R1", "--verified-on", "2026-03-20")
    assert verified["actual_percentile"] == pytest.approx(24.75)
    assert verified["pct_error"] == pytest.approx(10.0)
    assert verified["verdict"] == "accurate"
    accuracy = cli_ok("permit-limit", "accuracy")
    assert accuracy["mape_pct"] == pytest.approx(10.0)
    assert accuracy["bias_pct"] == pytest.approx(10.0)
    verifications = cli_ok("permit-limit", "verification-list", "--term", "T1")
    assert [row["code"] for row in verifications] == ["V1"]


def test_permit_limit_csv_and_transfer(cli: CliRunner, cli_ok: CliRunner, tmp_path: Path) -> None:
    _seed(cli_ok)
    cli(
        "permit-limit",
        "run-add",
        "R1",
        "--term",
        "T1",
        "--as-of",
        "2026-02-19",
        "--alert-code",
        "A1",
    )
    target = tmp_path / "terms.csv"
    exported = cli_ok("export-csv", "permit_limit_terms", str(target))
    assert exported["rows"] == 1
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("plant_code,permit_code,code,parameter")
    assert "NORTH,P1,T1,bod5,percentile,95.0,25.0" in lines[1]
    runs_target = tmp_path / "runs.csv"
    assert cli_ok("export-csv", "permit_percentile_runs", str(runs_target))["rows"] == 1
    assert "0.9" in runs_target.read_text(encoding="utf-8")
    alerts_target = tmp_path / "alerts.csv"
    assert cli_ok("export-csv", "permit_forecast_alerts", str(alerts_target))["rows"] == 1
    bundle = cli_ok("export", str(tmp_path / "bundle.json"))
    assert bundle["counts"]["permit_limit_terms"] == 1
    assert bundle["counts"]["permit_percentile_runs"] == 1
    assert bundle["counts"]["permit_forecast_alerts"] == 1


def test_permit_limit_permissions_classification() -> None:
    assert permissions.required_role("permit_limit_forecast") == "viewer"
    assert permissions.required_role("permit_limit_headroom") == "viewer"
    assert permissions.required_role("permit_limit_risk_register") == "viewer"
    assert permissions.required_role("permit_limit_term_status") == "supervisor"
    assert permissions.required_role("permit_limit_term_add") == "operator"
    assert permissions.required_role("permit_limit_run_add") == "operator"
    assert permissions.required_role("permit_limit_verify") == "operator"


def test_permit_limit_text_mode(db: str, cli_ok: CliRunner, capsys: Any) -> None:
    _seed(cli_ok)
    capsys.readouterr()
    code = main(
        [
            "--db",
            db,
            "--actor",
            ACTOR,
            "permit-limit",
            "forecast",
            "--term",
            "T1",
            "--as-of",
            "2026-02-19",
        ]
    )
    assert code == 1
    output = capsys.readouterr().out
    assert "risk_band" in output
    assert "high" in output


def test_permit_limit_bad_input_exit_two(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    code, payload = cli("permit-limit", "forecast", "--term", "NOPE", "--as-of", "2026-02-19")
    assert code == 2
    assert payload["error"] == "not_found"
    code, payload = cli(
        "permit-limit",
        "term-add",
        "T2",
        "--permit",
        "P1",
        "--parameter",
        "bod5",
        "--limit-value",
        "25",
        "--unit",
        "NTU",
        "--effective-from",
        "2026-01-01",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
