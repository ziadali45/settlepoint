"""Trade-charging CLI: JSON and text modes, exit codes, CSV, transfer."""

from __future__ import annotations

from pathlib import Path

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


def test_adjustment_reconciliation_and_reports_cli(
    cli: CliRunner, cli_ok: CliRunner, db: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    seed_cli(cli_ok)
    note = cli_ok(
        "trade-charging",
        "adjustment-add",
        "ADJ1",
        "--charge",
        "CH1",
        "--kind",
        "credit",
        "--reason-code",
        "meter_error",
        "--amount",
        "40.00",
    )
    assert note["amount_cents"] == 4000  # type: ignore[index]
    code, error = cli("trade-charging", "adjustment-transition", "ADJ1", "approved")
    assert (code, error["error"]) == (2, "invalid_input")  # type: ignore[index]
    for status in ("approved", "applied"):
        assert (
            main(
                [
                    "--db",
                    db,
                    "--actor",
                    "sue",
                    "--json",
                    "trade-charging",
                    "adjustment-transition",
                    "ADJ1",
                    status,
                ]
            )
            == 0
        )
        capsys.readouterr()
    code, effective = cli("trade-charging", "effective-total", "CH1")
    assert (code, effective["effective_cents"]) == (0, 50000)  # type: ignore[index]
    assert cli_ok("trade-charging", "adjustment-show", "ADJ1")["status"] == "applied"  # type: ignore[index]
    assert cli_ok("trade-charging", "adjustment-list", "--charge", "CH1")[0]["code"] == "ADJ1"  # type: ignore[index]
    code, recon = cli("trade-charging", "reconciliation-add", "REC1", "--charge", "CH1")
    assert (code, recon["variance_cents"]) == (0, 0)  # type: ignore[index]
    assert cli_ok("trade-charging", "reconciliation-show", "REC1")["status"] == "open"  # type: ignore[index]
    assert cli_ok("trade-charging", "reconciliation-list")[0]["code"] == "REC1"  # type: ignore[index]
    moved = cli_ok("trade-charging", "reconciliation-transition", "REC1", "accepted")
    assert moved["status"] == "accepted"  # type: ignore[index]
    code, forecast = cli(
        "trade-charging",
        "forecast",
        "--consent",
        "TE1",
        "--forecast-days",
        "1",
        "--basis-days",
        "31",
        "--as-of",
        "2026-03-31",
    )
    assert (code, forecast["projected_cents"]) == (0, 54000)  # type: ignore[index]
    code, what_if = cli(
        "trade-charging",
        "tariff-what-if",
        "--consent",
        "TE1",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--alt-fixed",
        "50",
        "--alt-volume",
        "0.10",
    )
    assert (code, what_if["alternative_cents"]) == (0, 9000)  # type: ignore[index]
    code, compare = cli(
        "trade-charging",
        "tariff-compare",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
    )
    assert (code, compare["consents"][0]["cents_per_m3"]) == (0, 125.0)  # type: ignore[index]
    code, arrears = cli("trade-charging", "arrears", "--as-of", "2026-06-15")
    assert (code, arrears["outstanding_cents"]) == (0, 0)  # type: ignore[index]
    code, trend = cli("trade-charging", "trend", "--consent", "TE1")
    assert (code, trend["total_cents"]) == (1, 54000)  # type: ignore[index]
    code, grouped = cli(
        "trade-charging",
        "compare",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--by",
        "customer",
    )
    assert (code, grouped["groups"][0]["group_code"]) == (0, "ACME")  # type: ignore[index]
    code, watchlist = cli(
        "trade-charging", "watchlist", "--plant", "NORTH", "--as-of", "2026-07-01"
    )
    assert code == 1
    assert "draft_charges" in watchlist["flagged"][0]["reasons"]  # type: ignore[index]
    code, statement = cli("trade-charging", "statement", "--customer", "ACME")
    assert (code, statement["effective_cents"]) == (1, 50000)  # type: ignore[index]
    code, summary = cli(
        "trade-charging",
        "summary",
        "--plant",
        "NORTH",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
    )
    assert (code, summary["draft_cents"]) == (0, 54000)  # type: ignore[index]
    target = tmp_path / "adjustments.csv"
    exported = cli_ok("export-csv", "charge_adjustments", str(target))
    assert exported["rows"] == 1  # type: ignore[index]
    assert "ADJ1" in target.read_text(encoding="utf-8")
    bundle = cli_ok("export", str(tmp_path / "bundle.json"))
    assert bundle["counts"]["charge_adjustments"] == 1  # type: ignore[index]
    assert bundle["counts"]["charge_reconciliations"] == 1  # type: ignore[index]
