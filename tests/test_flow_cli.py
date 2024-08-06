"""Drought and CSO CLI: JSON payloads, text mode and exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


def seed_catchment(cli_ok: CliRunner) -> None:
    cli_ok(
        "catchment",
        "add",
        "NE",
        "North East",
        "--plant",
        "NORTH",
        "--area-ha",
        "100",
        "--population-equivalent",
        "10000",
    )


def seed_drought(cli_ok: CliRunner) -> None:
    seed_catchment(cli_ok)
    cli_ok(
        "drought",
        "plan-add",
        "DRY-NE",
        "--catchment",
        "NE",
        "--normal-flow-m3d",
        "2000",
        "--watch-flow-m3d",
        "1500",
        "--restriction-flow-m3d",
        "1000",
        "--severe-flow-m3d",
        "600",
        "--trunk-diameter-mm",
        "200",
        "--min-velocity-ms",
        "0.6",
    )


def test_drought_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_drought(cli_ok)
    code, shown = cli("drought", "plan-show", "DRY-NE")
    assert code == 1
    assert shown["partial"] is True
    assert cli_ok("drought", "plans", "--catchment", "NE")[0]["code"] == "DRY-NE"
    observed = cli_ok(
        "drought",
        "observe",
        "O1",
        "--plan",
        "DRY-NE",
        "--on-date",
        "2026-07-01",
        "--flow-m3d",
        "1800",
    )
    assert observed["implied_stage"] == "normal"
    code, severe = cli(
        "drought",
        "observe",
        "O2",
        "--plan",
        "DRY-NE",
        "--on-date",
        "2026-07-02",
        "--flow-m3d",
        "500",
        "--temperature-c",
        "24",
    )
    assert code == 1
    assert severe["problems"] == ["sediment_deposition", "septicity_odour"]
    code, assessed = cli("drought", "assess", "--plan", "DRY-NE")
    assert code == 1
    assert assessed["recommendation"] == "escalate"
    assert assessed["recommended_stage"] == "severe"
    staged = cli_ok(
        "drought",
        "stage-set",
        "S1",
        "--plan",
        "DRY-NE",
        "--stage",
        "severe",
        "--on-date",
        "2026-07-02",
        "--reason",
        "flow collapsed",
    )
    assert staged["current_stage"] == "severe"
    history = cli_ok("drought", "stage-history", "--plan", "DRY-NE")
    assert history[0]["to_stage"] == "severe"
    code, observations = cli("drought", "observations", "--plan", "DRY-NE")
    assert code == 1
    assert [row["code"] for row in observations] == ["O1", "O2"]
    code, balance = cli("drought", "water-balance", "--plan", "DRY-NE")
    assert code == 1
    assert balance["classification"] == "exfiltration_or_under_registration"
    code, summary = cli("drought", "summary", "--plan", "DRY-NE")
    assert code == 1
    assert summary["high_odour_days"] == 1
    trend = cli_ok("drought", "trend", "--plan", "DRY-NE")
    assert trend["months"][0]["month"] == "2026-07"
    compared = cli_ok("drought", "compare", "--since", "2026-07-01", "--until", "2026-07-31")
    assert compared["driest_plan"] == "DRY-NE"
    suspended = cli_ok("drought", "plan-status", "DRY-NE", "suspended")
    assert suspended["status"] == "suspended"
