"""Blower optimisation and biosolids QA CLI: text, JSON, exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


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
