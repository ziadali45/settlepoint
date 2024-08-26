"""Blower optimisation and biosolids QA CLI: text, JSON, exit codes."""

from __future__ import annotations

import pytest

from settlepoint.cli import main
from tests.conftest import ACTOR, CliRunner


def _seed_blowers(cli_ok: CliRunner) -> None:
    cli_ok(
        "blower",
        "add",
        "B1",
        "Blower 1",
        "--plant",
        "NORTH",
        "--rated-airflow-nm3-h",
        "4000",
        "--rated-power-kw",
        "200",
        "--basin",
        "Lane 1",
    )
    cli_ok(
        "blower",
        "add",
        "B2",
        "Blower 2",
        "--plant",
        "NORTH",
        "--rated-airflow-nm3-h",
        "3000",
        "--rated-power-kw",
        "120",
        "--min-turndown-pct",
        "30",
        "--design-ote-pct",
        "30",
    )


def _observe(cli: CliRunner, code: str, on_date: str, dissolved: str) -> tuple[int, object]:
    return cli(
        "blower",
        "observe",
        code,
        "--blower",
        "B1",
        "--on-date",
        on_date,
        "--airflow-nm3-h",
        "2600",
        "--power-kw",
        "150",
        "--do-mg-l",
        dissolved,
        "--bod-removed-kg",
        "3000",
        "--nitrogen-removed-kg",
        "300",
        "--tariff",
        "0.125",
    )


def test_blower_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_blowers(cli_ok)
    listed = cli_ok("blower", "list", "--plant", "NORTH")
    assert [row["code"] for row in listed] == ["B1", "B2"]
    shown = cli_ok("blower", "show", "B1")
    assert shown["basin"] == "Lane 1"
    code, observed = _observe(cli, "O1", "2026-03-01", "2.0")
    assert code == 0
    assert observed["ote_pct"] == 24.95
    assert observed["energy_cost_cents"] == 45000
    assert observed["problems"] == []
    code, over = _observe(cli, "O2", "2026-03-02", "3.4")
    assert code == 1
    assert over["problems"] == ["over_aeration"]
    observations = cli_ok("blower", "observations", "--plant", "NORTH")
    assert [row["code"] for row in observations] == ["O1", "O2"]
    code, summary = cli("blower", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["problem_counts"] == {"over_aeration": 1}
    assert summary["energy_kwh"] == 7200.0
    trend = cli_ok("blower", "trend", "--plant", "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    compared = cli_ok("blower", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["most_efficient_plant"] == "NORTH"
    status = cli_ok("blower", "status", "B2", "standby")
    assert status["status"] == "standby"


def test_blower_setpoint_and_staging_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_blowers(cli_ok)
    setpoint = cli_ok(
        "blower",
        "setpoint",
        "--plant",
        "NORTH",
        "--bod-load-kg-d",
        "3000",
        "--nitrogen-load-kg-d",
        "300",
        "--temperature-c",
        "15",
        "--tariff",
        "0.125",
    )
    assert setpoint["recommended_do_mg_l"] == 0.8
    assert setpoint["flags"] == []
    code, over = cli(
        "blower",
        "setpoint",
        "--plant",
        "NORTH",
        "--bod-load-kg-d",
        "3000",
        "--nitrogen-load-kg-d",
        "300",
        "--temperature-c",
        "15",
        "--current-do-mg-l",
        "2.0",
    )
    assert code == 1
    assert over["flags"] == ["over_aeration"]
    code, staging = cli(
        "blower",
        "staging",
        "--plant",
        "NORTH",
        "--required-airflow-nm3-h",
        "2600",
        "--current-blowers",
        "B1",
        "--tariff",
        "0.125",
    )
    assert code == 1
    assert staging["recommended"]["blowers"][0]["code"] == "B2"
    assert staging["saving_cents_d"] == 11040
    code, infeasible = cli(
        "blower", "staging", "--plant", "NORTH", "--required-airflow-nm3-h", "500"
    )
    assert code == 1
    assert infeasible["flags"] == ["below_minimum_turndown"]
    code, payload = cli(
        "blower",
        "observe",
        "O1",
        "--blower",
        "B9",
        "--on-date",
        "2026-03-01",
        "--airflow-nm3-h",
        "2600",
        "--power-kw",
        "150",
        "--do-mg-l",
        "2",
        "--bod-removed-kg",
        "3000",
        "--nitrogen-removed-kg",
        "300",
    )
    assert code == 2
    assert payload["error"] == "not_found"
    code, payload = cli(
        "blower",
        "setpoint",
        "--plant",
        "NORTH",
        "--bod-load-kg-d",
        "3000",
        "--nitrogen-load-kg-d",
        "300",
        "--temperature-c",
        "15",
        "--tariff",
        "0.123456",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"


def _sample_args(code: str, cadmium: str) -> tuple[str, ...]:
    return (
        "biosolids-qa",
        "sample-add",
        code,
        "--batch",
        "SB1",
        "--on-date",
        "2026-03-10",
        "--route",
        "land_application",
        "--dry-solids-pct",
        "25",
        "--volatile-solids-pct",
        "60",
        "--vs-reduction-pct",
        "45",
        "--e-coli-cfu-per-g-ds",
        "500",
        "--cadmium-mg-kg-ds",
        cadmium,
        "--lead-mg-kg-ds",
        "100",
        "--zinc-mg-kg-ds",
        "1000",
        "--copper-mg-kg-ds",
        "500",
        "--nickel-mg-kg-ds",
        "100",
        "--mercury-mg-kg-ds",
        "5",
        "--nitrogen-pct-ds",
        "4",
        "--phosphorus-pct-ds",
        "2",
    )


def test_biosolids_qa_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "sludge",
        "add",
        "SB1",
        "--plant",
        "NORTH",
        "--produced-on",
        "2026-03-01",
        "--wet-tonnes",
        "100",
        "--dry-solids-pct",
        "25",
    )
    code, failed = cli(*_sample_args("Q1", "50"))
    assert code == 1
    assert failed["verdict"] == "fail"
    assert failed["worst_parameter"] == "cadmium_mg_kg_ds"
    code, payload = cli(
        "biosolids-qa",
        "decide",
        "D1",
        "--batch",
        "SB1",
        "--decision",
        "released",
        "--on-date",
        "2026-03-11",
    )
    assert code == 2
    assert payload["error"] == "conflict"
    code, held = cli(
        "biosolids-qa",
        "decide",
        "D1",
        "--batch",
        "SB1",
        "--decision",
        "held",
        "--on-date",
        "2026-03-11",
        "--reason",
        "cadmium failure",
    )
    assert code == 1
    assert held["decision"] == "held"
    code, standing = cli("biosolids-qa", "batch", "SB1")
    assert code == 1
    assert standing["release_state"] == "held"
    limits = cli_ok("biosolids-qa", "limits", "--route", "land_application")
    assert limits["route"] == "land_application"
    samples = cli_ok("biosolids-qa", "samples", "--plant", "NORTH", "--verdict", "fail")
    assert [row["code"] for row in samples] == ["Q1"]
    code, shown = cli("biosolids-qa", "sample-show", "Q1")
    assert code == 1
    assert shown["verdict"] == "fail"
    decisions = cli_ok("biosolids-qa", "decisions", "--batch", "SB1")
    assert [row["code"] for row in decisions] == ["D1"]
    code, summary = cli("biosolids-qa", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["verdict_counts"]["fail"] == 1
    trend = cli_ok("biosolids-qa", "trend", "--plant", "NORTH")
    assert trend["months"][0]["samples"] == 1
    code, cohorts = cli("biosolids-qa", "cohorts", "--plant", "NORTH")
    assert code == 1
    assert cohorts["weakest_route"] == "land_application"
    compared = cli_ok("biosolids-qa", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["best_pass_rate_plant"] == "NORTH"


def test_air_cli_text_mode(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        main(
            [
                "--db",
                db,
                "--actor",
                ACTOR,
                "blower",
                "add",
                "B1",
                "Blower 1",
                "--plant",
                "NORTH",
                "--rated-airflow-nm3-h",
                "4000",
                "--rated-power-kw",
                "200",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "B1" in out
    assert "Blower 1" in out
