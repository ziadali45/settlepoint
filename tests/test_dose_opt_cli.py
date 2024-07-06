"""Dosing optimisation CLI: trials, fit, recommendation, ranking."""

from __future__ import annotations

import pytest

from tests.conftest import CliRunner


def _seed_trials(cli_ok: CliRunner) -> None:
    cli_ok("chemical", "add", "FERRIC", "Ferric chloride", "--unit", "kg", "--unit-cost", "0.80")
    for index, dose in enumerate((2.0, 5.0, 10.0, 20.0, 40.0, 80.0)):
        removal = 0.9 * dose / (5.0 + dose)
        cli_ok(
            "dose-opt",
            "trial-add",
            f"C{index}",
            "--plant",
            "NORTH",
            "--chemical",
            "FERRIC",
            "--parameter",
            "total_phosphorus",
            "--on-date",
            f"2026-03-{index + 1:02d}",
            "--dose-mg-l",
            str(dose),
            "--flow-m3d",
            "20000",
            "--influent-mg-l",
            "6",
            "--effluent-mg-l",
            str(round(6.0 * (1.0 - removal), 6)),
        )


def test_dose_opt_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_trials(cli_ok)
    trials = cli_ok("dose-opt", "trials", "--plant", "NORTH", "--chemical", "FERRIC")
    assert len(trials) == 6
    fit = cli_ok(
        "dose-opt",
        "fit",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
    )
    assert fit["confidence"] == "high"
    assert fit["max_removal_pct"] == pytest.approx(90.0, abs=0.5)
    advice = cli_ok(
        "dose-opt",
        "recommend",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
        "--influent-mg-l",
        "6",
        "--target-mg-l",
        "1.2",
        "--flow-m3d",
        "20000",
    )
    assert advice["recommended_dose_mg_l"] == pytest.approx(40.0, abs=1.0)
    code, over = cli(
        "dose-opt",
        "recommend",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
        "--influent-mg-l",
        "6",
        "--target-mg-l",
        "1.2",
        "--flow-m3d",
        "20000",
        "--current-dose-mg-l",
        "80",
    )
    assert code == 1
    assert over["flags"] == ["over_dosing"]
    summary = cli_ok(
        "dose-opt",
        "summary",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
    )
    assert summary["chemical_cost_cents"] == 251200
    trend = cli_ok(
        "dose-opt",
        "trend",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
    )
    assert trend["months"][0]["trials"] == 6
    compared = cli_ok(
        "dose-opt",
        "compare",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    assert compared["cheapest_cost_per_kg"] == "NORTH"


def test_dose_opt_cli_refusals(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_trials(cli_ok)
    code, payload = cli(
        "dose-opt",
        "trial-add",
        "C0",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
        "--on-date",
        "2026-03-09",
        "--dose-mg-l",
        "10",
        "--flow-m3d",
        "20000",
        "--influent-mg-l",
        "6",
        "--effluent-mg-l",
        "2",
    )
    assert code == 2
    assert payload["error"] == "duplicate"
    code, payload = cli(
        "dose-opt",
        "fit",
        "--plant",
        "NOWHERE",
        "--chemical",
        "FERRIC",
        "--parameter",
        "total_phosphorus",
    )
    assert code == 2
    assert payload["error"] == "not_found"
    code, thin = cli(
        "dose-opt",
        "recommend",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--parameter",
        "bod5",
        "--influent-mg-l",
        "200",
        "--target-mg-l",
        "25",
        "--flow-m3d",
        "20000",
    )
    assert code == 1
    assert thin["flags"] == ["insufficient_trials"]
