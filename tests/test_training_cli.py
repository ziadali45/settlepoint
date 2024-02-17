"""Training CLI surface and exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_training_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok("operator", "add", "OP1", "Olive One", "--licence-level", "operator")
    cli_ok("operator", "add", "OP2", "Sam Senior", "--licence-level", "senior")
    course = cli_ok(
        "training",
        "course-add",
        "SAFE",
        "Site safety",
        "safety",
        "--duration-hours",
        "4",
        "--validity-months",
        "12",
        "--required-for-role",
        "all",
    )
    assert course["required_for_role"] == "all"
    assert cli_ok("training", "course-show", "SAFE")["validity_months"] == 12
    assert [c["code"] for c in cli_ok("training", "courses")] == ["SAFE"]
    cli_ok("training", "enrol", "E1", "SAFE", "OP1", "--booked-on", "2026-01-05")
    passed = cli_ok("training", "record", "E1", "--attended-on", "2026-01-31", "--score-pct", "80")
    assert passed["status"] == "passed"
    assert passed["expires_on"] == "2027-01-31"
    assert passed["pass_mark_pct"] == 70.0
    cli_ok("training", "enrol", "E2", "SAFE", "OP2", "--booked-on", "2026-01-05")
    code, failed = cli(
        "training", "record", "E2", "--attended-on", "2026-01-20", "--score-pct", "65"
    )
    assert code == 1 and failed["status"] == "failed"
    assert [row["code"] for row in cli_ok("training", "enrolments", "--status", "passed")] == ["E1"]
    # OP2 is missing the required course: matrix, summary,
    # transcript and forecast all answer negatively.
    code, matrix = cli("training", "matrix", "--as-of", "2026-03-01")
    assert code == 1
    assert matrix["coverage_pct"] == 50.0 and matrix["gaps"] == 1
    code, summary = cli("training", "summary", "--as-of", "2026-03-01")
    assert code == 1 and summary["pass_rate_pct"] == 50.0
    code, transcript = cli("training", "transcript", "OP2", "--as-of", "2026-03-01")
    assert code == 1 and transcript["gaps"] == 1
    assert cli_ok("training", "transcript", "OP1", "--as-of", "2026-03-01")["gaps"] == 0
    code, forecast = cli("training", "forecast", "--within-days", "30", "--as-of", "2026-03-01")
    assert code == 1 and forecast["total_seats"] == 1
    assert forecast["total_hours"] == 4.0
    code, expiring = cli("training", "expiring", "--within-days", "90", "--as-of", "2027-02-01")
    assert code == 1 and expiring["expired"] == 1
    # Cancel path and a duplicate live enrolment (exit 2).
    cli_ok("training", "enrol", "E3", "SAFE", "OP2", "--booked-on", "2026-03-01")
    assert cli_ok("training", "cancel", "E3")["status"] == "cancelled"
    code, _ = cli("training", "enrol", "E4", "SAFE", "OP1", "--booked-on", "2026-06-01")
    assert code == 2
