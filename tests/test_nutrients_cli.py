"""Nutrient CLI surface: targets, record, summary, dosing plan."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_nutrients_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "nutrients",
        "target-set",
        "TGT1",
        "--plant",
        "NORTH",
        "--effective-from",
        "2026-01-01",
        "--tn-limit-mg-l",
        "10",
        "--tp-limit-mg-l",
        "1",
        "--ammonia-limit-mg-l",
        "2",
    )
    recorded = cli_ok(
        "nutrients",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--flow-m3d",
        "20000",
        "--influent-tn-mg-l",
        "45",
        "--effluent-tn-mg-l",
        "8",
        "--influent-ammonia-mg-l",
        "30",
        "--effluent-ammonia-mg-l",
        "0.8",
        "--influent-tp-mg-l",
        "6",
        "--effluent-tp-mg-l",
        "0.6",
    )
    assert recorded["compliant"] is True
    assert cli_ok("nutrients", "readings", "--plant", "NORTH")
    assert cli_ok("nutrients", "targets", "--plant", "NORTH")
    code, summary = cli("nutrients", "summary", "--plant", "NORTH")
    assert code == 0
    assert summary["days"] == 1
    assert cli_ok("nutrients", "trend", "--plant", "NORTH")["months"]
    code, _compared = cli("nutrients", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert code == 0
    plan = cli_ok(
        "nutrients",
        "dosing-plan",
        "--flow-m3d",
        "20000",
        "--influent-tn-mg-l",
        "45",
        "--target-tn-mg-l",
        "10",
        "--influent-cod-mg-l",
        "100",
        "--influent-tp-mg-l",
        "6",
        "--target-tp-mg-l",
        "0.5",
    )
    assert plan["carbon_as_cod_kg_per_day"] > 0
    code, outlook = cli(
        "nutrients", "cold-outlook", "--plant", "NORTH", "--forecast-temperature-c", "15"
    )
    assert code == 0
    assert outlook["similar_days"] == 1
