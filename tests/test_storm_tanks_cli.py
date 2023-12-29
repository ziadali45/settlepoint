"""Storm-tank CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_storm_tank_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    added = cli_ok(
        "storm-tank",
        "add",
        "ST1",
        "--plant",
        "NORTH",
        "Storm tank 1",
        "--capacity-m3",
        "5000",
        "--max-emptying-rate-m3h",
        "250",
    )
    assert added["available_m3"] == 5000.0
    cli_ok(
        "storm-tank",
        "event",
        "E1",
        "ST1",
        "fill",
        "--started-at",
        "2026-03-01T10:00:00Z",
        "--volume-m3",
        "3000",
    )
    assert cli_ok("storm-tank", "show", "ST1")["current_level_m3"] == 3000.0
    assert cli_ok("storm-tank", "list", "--plant", "NORTH")
    assert cli_ok("storm-tank", "events", "--tank", "ST1")
    code, summary = cli("storm-tank", "summary", "ST1")
    assert code == 0
    assert summary["fills"] == 1
    code, readiness = cli(
        "storm-tank", "readiness", "--plant", "NORTH", "--as-of", "2026-03-02T00:00:00Z"
    )
    assert code == 0
    assert readiness["available_m3"] == 2000.0
    plan = cli_ok("storm-tank", "emptying-plan", "ST1", "--available-rate-m3h", "250")
    assert plan["hours_to_empty"] == 12.0
    code, check = cli(
        "storm-tank", "capacity-check", "--plant", "NORTH", "--forecast-runoff-m3", "3000"
    )
    assert code == 1
    assert check["covers_forecast"] is False
    cli_ok(
        "storm-tank",
        "event",
        "E2",
        "ST1",
        "empty",
        "--started-at",
        "2026-03-02T08:00:00Z",
        "--volume-m3",
        "3000",
    )
    assert cli_ok("storm-tank", "status", "ST1", "maintenance")["status"] == "maintenance"
