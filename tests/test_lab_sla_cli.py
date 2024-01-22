"""Lab SLA CLI surface and exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_lab_sla_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    policy = cli_ok(
        "lab-sla",
        "policy-add",
        "P1",
        "--plant",
        "NORTH",
        "Routine",
        "routine",
        "--turnaround-hours",
        "48",
        "--effective-from",
        "2026-01-01",
    )
    assert policy["turnaround_hours"] == 48.0
    cli_ok(
        "lab-sla",
        "policy-add",
        "P2",
        "--plant",
        "NORTH",
        "Urgent",
        "urgent",
        "--turnaround-hours",
        "8",
        "--effective-from",
        "2026-01-01",
    )
    policies = cli_ok("lab-sla", "policies", "--plant", "NORTH")
    assert [row["code"] for row in policies] == ["P1", "P2"]
    in_force = cli_ok("lab-sla", "policy", "--plant", "NORTH", "urgent", "--on", "2026-01-15")
    assert in_force["code"] == "P2"
    code, missing = cli("lab-sla", "policy", "--plant", "NORTH", "critical", "--on", "2026-01-15")
    assert code == 1
    assert missing is None
    job = cli_ok(
        "lab-sla",
        "receive",
        "J1",
        "--plant",
        "NORTH",
        "S1",
        "--parameter",
        "bod5",
        "--received-at",
        "2026-01-10T08:00:00Z",
    )
    assert job["due_at"] == "2026-01-12T08:00:00Z"
    assert job["status"] == "received"
    started = cli_ok(
        "lab-sla", "start", "J1", "--started-at", "2026-01-10T10:00:00Z", "--analyst", "sam"
    )
    assert started["analyst"] == "sam"
    reported = cli_ok("lab-sla", "report", "J1", "--reported-at", "2026-01-11T08:00:00Z")
    assert reported["elapsed_hours"] == 24.0
    assert reported["on_time"] is True
    cli_ok(
        "lab-sla",
        "receive",
        "J2",
        "--plant",
        "NORTH",
        "S2",
        "--parameter",
        "ammonia_n",
        "--priority",
        "urgent",
        "--received-at",
        "2026-01-10T08:00:00Z",
    )
    cli_ok("lab-sla", "start", "J2", "--started-at", "2026-01-10T09:00:00Z", "--analyst", "sam")
    code, breached = cli("lab-sla", "report", "J2", "--reported-at", "2026-01-10T20:00:00Z")
    assert code == 1
    assert breached["overdue_hours"] == 4.0
    jobs = cli_ok("lab-sla", "jobs", "--plant", "NORTH", "--status", "reported")
    assert sorted(row["code"] for row in jobs) == ["J1", "J2"]
    assert cli_ok("lab-sla", "show", "J1")["status"] == "reported"
    code, verdict = cli("lab-sla", "verdict", "J2")
    assert code == 1
    assert verdict["breach"] is True
    assert verdict["remaining_hours"] == -4.0
    code, summary = cli("lab-sla", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["on_time_pct"] == 50.0
    assert summary["breaches"] == 1
    trend = cli_ok("lab-sla", "trend", "--plant", "NORTH")
    assert trend["months"][0]["month"] == "2026-01"
    assert trend["months"][0]["mean_turnaround_hours"] == 18.0
    cli_ok(
        "lab-sla",
        "receive",
        "J3",
        "--plant",
        "NORTH",
        "S3",
        "--parameter",
        "tss",
        "--received-at",
        "2026-01-10T08:00:00Z",
    )
    code, backlog = cli("lab-sla", "backlog", "--plant", "NORTH", "--as-of", "2026-01-20T08:00:00Z")
    assert code == 1
    assert backlog["overdue"] == 1
    assert backlog["oldest_job"] == "J3"
    code, forecast = cli(
        "lab-sla", "forecast", "--plant", "NORTH", "--as-of", "2026-01-20T08:00:00Z"
    )
    assert code == 1
    assert [row["code"] for row in forecast["at_risk"]] == ["J3"]
    cancelled = cli_ok("lab-sla", "cancel", "J3", "--cancelled-at", "2026-01-20T09:00:00Z")
    assert cancelled["status"] == "cancelled"
    compared = cli_ok("lab-sla", "compare", "--since", "2026-01-01", "--until", "2026-01-31")
    assert compared["best_on_time"] == "NORTH"
    assert compared["plants"][0]["on_time_pct"] == 50.0
