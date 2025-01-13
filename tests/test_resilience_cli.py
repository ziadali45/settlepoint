"""Resilience CLI: exits, JSON payloads and refusals."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_resilience_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    code, assessed = cli(
        "resilience",
        "assess-add",
        "RA1",
        "--plant",
        "NORTH",
        "--assessed-on",
        "2026-01-10",
        "--consequence",
        "5",
        "--likelihood",
        "4",
    )
    assert code == 1  # extreme band
    assert isinstance(assessed, dict)
    assert assessed["risk_score"] == 20
    code, exposure = cli(
        "resilience",
        "exposure-set",
        "EX1",
        "--plant",
        "NORTH",
        "--hazard",
        "flood",
        "--scenario",
        "2050",
        "--level",
        "5",
        "--assessed-on",
        "2026-01-15",
    )
    assert code == 1
    assert isinstance(exposure, dict) and exposure["level_label"] == "severe"
    option = cli_ok(
        "resilience",
        "option-add",
        "OP1",
        "--assessment",
        "RA1",
        "--name",
        "Flood wall",
        "--kind",
        "barrier",
        "--cost",
        "120000",
        "--risk-reduction-pct",
        "60",
    )
    assert isinstance(option, dict) and option["residual_score"] == 8.0
    cli_ok(
        "resilience",
        "plan-add",
        "PL1",
        "--plant",
        "NORTH",
        "--name",
        "Climate plan",
        "--horizon-year",
        "2030",
        "--budget",
        "200000",
    )
    cli_ok(
        "resilience",
        "action-add",
        "AC1",
        "--plan",
        "PL1",
        "--title",
        "Build wall",
        "--priority",
        "1",
        "--due-on",
        "2026-03-01",
        "--option",
        "OP1",
        "--owner",
        "sam",
    )
    code, actions = cli("resilience", "action-list", "--plan", "PL1", "--as-of", "2026-06-01")
    assert code == 1  # overdue
    assert isinstance(actions, list) and actions[0]["overdue"] is True
    code, summary = cli(
        "resilience",
        "summary",
        "--plant",
        "NORTH",
        "--since",
        "2026-01-01",
        "--until",
        "2026-12-31",
    )
    assert code == 1
    assert isinstance(summary, dict)
    assert summary["extreme_assessments"] == 1
    assert summary["overdue_actions"] == 1
    code, payload = cli(
        "resilience",
        "assess-add",
        "RA2",
        "--plant",
        "NORTH",
        "--assessed-on",
        "2026-01-10",
        "--consequence",
        "9",
        "--likelihood",
        "1",
    )
    assert code == 2
    assert isinstance(payload, dict) and payload["error"] == "invalid_input"
    listed = cli_ok("resilience", "assess-list", "--plant", "NORTH", "--band", "extreme")
    assert isinstance(listed, list) and [row["code"] for row in listed] == ["RA1"]
    trend = cli_ok("resilience", "trend", "--plant", "NORTH")
    assert isinstance(trend, dict) and trend["months"][0]["month"] == "2026-01"
