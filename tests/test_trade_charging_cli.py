"""Trade-charging CLI: JSON and text modes, exit codes, CSV, transfer."""

from __future__ import annotations

import pytest

from settlepoint.cli import main
from tests.conftest import ACTOR, CliRunner


def seed_cli(cli_ok: CliRunner) -> None:
    cli_ok("customer", "add", "ACME", "Acme Foods")
    cli_ok(
        "consent",
        "add",
        "TE1",
        "--customer",
        "ACME",
        "--plant",
        "NORTH",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2026-12-31",
        "--max-daily-flow-m3",
        "500",
    )
    cli_ok(
        "consent",
        "tariff-set",
        "TE1",
        "--fixed",
        "100",
        "--reception-per-m3",
        "0.20",
        "--volume-per-m3",
        "0.30",
        "--bod-per-kg",
        "1.50",
        "--ss-per-kg",
        "1.00",
        "--exceedance-surcharge-pct",
        "25",
    )
    cli_ok("consent", "discharge", "TE1", "2026-03-01", "400")
    cli_ok("consent", "result-add", "TE1", "2026-03-01", "bod5", "200", "mg/L")
    cli_ok("consent", "result-add", "TE1", "2026-03-01", "tss", "300", "mg/L")
    charge = cli_ok(
        "consent",
        "charge-create",
        "CH1",
        "--consent",
        "TE1",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    # 400 m3: fixed 10000 + volume 20000 + BOD 80kg*150 + SS 120kg*100.
    assert charge["total_cents"] == 54000  # type: ignore[index]


def test_campaign_cli(
    cli: CliRunner, cli_ok: CliRunner, db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_cli(cli_ok)
    campaign = cli_ok(
        "trade-charging",
        "campaign-add",
        "CAMP1",
        "--consent",
        "TE1",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--planned-samples",
        "2",
    )
    assert campaign["missing_samples"] == 2  # type: ignore[index]
    moved = cli_ok("trade-charging", "campaign-status", "CAMP1", "active")
    assert moved["status"] == "active"  # type: ignore[index]
    cli_ok(
        "trade-charging",
        "sample-add",
        "S1",
        "--campaign",
        "CAMP1",
        "--sampled-on",
        "2026-03-05",
        "--aliquots",
        "4",
        "--composite-hours",
        "24",
        "--bod-mg-l",
        "210",
        "--ss-mg-l",
        "310",
    )
    code, progress = cli("trade-charging", "campaign-progress", "CAMP1")
    assert (code, progress["coverage_pct"]) == (1, 50.0)  # type: ignore[index]
    listed = cli_ok("trade-charging", "campaign-list", "--consent", "TE1")
    assert listed[0]["code"] == "CAMP1"  # type: ignore[index]
    samples = cli_ok("trade-charging", "sample-list", "--campaign", "CAMP1")
    assert samples[0]["code"] == "S1"  # type: ignore[index]
    code, profile = cli(
        "trade-charging",
        "strength-profile",
        "--consent",
        "TE1",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
    )
    assert (code, profile["campaign_mean_bod_mg_l"]) == (0, 210.0)  # type: ignore[index]
    code, rejected = cli("trade-charging", "sample-status", "S1", "rejected")
    assert (code, rejected["status"]) == (1, "rejected")  # type: ignore[index]
    assert main(["--db", db, "--actor", ACTOR, "trade-charging", "campaign-show", "CAMP1"]) == 0
    assert "CAMP1" in capsys.readouterr().out
