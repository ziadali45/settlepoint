"""Storm compliance CLI: exit codes, JSON payloads and text mode."""

from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from settlepoint.cli import main
from tests.conftest import CliRunner


def _seed_cli(cli_ok: Callable[..., object]) -> None:
    cli_ok("catchment", "add", "NE", "--plant", "NORTH", "North East", "--area-ha", "100")
    cli_ok(
        "storm-compliance",
        "target-add",
        "TNE",
        "--catchment",
        "NE",
        "--effective-from",
        "2026-01-01",
        "--max-spills",
        "5",
        "--max-duration-hours",
        "20",
    )
    for day in range(1, 29):
        cli_ok(
            "storm-compliance",
            "monitor-record",
            "--catchment",
            "NE",
            "--read-on",
            f"2026-02-{day:02d}",
            "--rainfall-mm",
            "2",
            "--uptime-pct",
            "100",
        )
    cli_ok(
        "overflow",
        "add",
        "OV4",
        "--catchment",
        "NE",
        "--started-at",
        "2026-02-09T01:00:00Z",
        "--cause",
        "blockage",
        "--estimated-volume-m3",
        "50",
        "--ended-at",
        "2026-02-09T02:00:00Z",
    )


def test_storm_compliance_cli_workflow(
    cli: CliRunner, cli_ok: Callable[..., object], db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_cli(cli_ok)
    code, payload = cli(
        "storm-compliance",
        "classification",
        "--catchment",
        "NE",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
    )
    assert code == 1
    assert payload["classification"] == "breach"  # type: ignore[index]
    assert payload["spills_per_100mm"] == 1.7857  # type: ignore[index]
    code, payload = cli(
        "storm-compliance",
        "dry-spills",
        "--plant",
        "NORTH",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
    )
    assert code == 1
    assert payload["uninvestigated_codes"] == ["OV4"]  # type: ignore[index]
    opened = cli_ok(
        "storm-compliance",
        "investigation-open",
        "INV1",
        "--overflow",
        "OV4",
        "--opened-on",
        "2026-02-10",
        "--due-on",
        "2026-02-20",
        "--owner",
        "sam",
    )
    assert opened["status"] == "open"  # type: ignore[index]
    cli_ok(
        "storm-compliance",
        "period-add",
        "RET1",
        "--plant",
        "NORTH",
        "--kind",
        "monthly",
        "--period-start",
        "2026-02-01",
        "--period-end",
        "2026-02-28",
        "--due-on",
        "2026-03-31",
    )
    frozen = cli_ok("storm-compliance", "period-freeze", "RET1")
    assert frozen["status"] == "prepared"  # type: ignore[index]
    code, payload = cli(
        "storm-compliance", "check-set", "RET1", "--check", "events_reconciled", "--status", "pass"
    )
    assert code == 1
    for key in ("durations_complete", "dry_spills_investigated", "monitor_coverage_reviewed"):
        code, _payload = cli(
            "storm-compliance", "check-set", "RET1", "--check", key, "--status", "pass"
        )
        assert code == 1
    cli_ok(
        "storm-compliance", "check-set", "RET1", "--check", "targets_applied", "--status", "pass"
    )
    # The preparer (alice) cannot sign off; the error exits 2.
    code, payload = cli("storm-compliance", "period-sign-off", "RET1")
    assert code == 2
    assert payload["error"] == "conflict"  # type: ignore[index]
    argv = ["--db", db, "--actor", "bob", "--json", "storm-compliance", "period-sign-off"]
    signed_code = main([*argv, "RET1", "--signed-off-on", "2026-03-10"])
    signed = json.loads(capsys.readouterr().out)
    assert signed_code == 0
    assert signed["signed_off_by"] == "bob"
    code, payload = cli("storm-compliance", "period-submit", "RET1", "--submitted-on", "2026-04-02")
    assert code == 1
    assert payload["submitted_late"] is True  # type: ignore[index]
    score = cli_ok("storm-compliance", "completeness", "RET1")
    assert score["score_pct"] == 100.0  # type: ignore[index]


def test_storm_compliance_cli_lists_and_text(
    cli: CliRunner, cli_ok: Callable[..., object], db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed_cli(cli_ok)
    code, payload = cli(
        "storm-compliance",
        "watchlist",
        "--plant",
        "NORTH",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
        "--as-of",
        "2026-02-15",
    )
    assert code == 1
    assert payload["count"] == 2  # type: ignore[index]
    assert cli_ok("storm-compliance", "target-list", "--plant", "NORTH")
    assert cli_ok("storm-compliance", "target-show", "TNE")["max_spills"] == 5  # type: ignore[index]
    assert len(cli_ok("storm-compliance", "monitor-list", "--catchment", "NE")) == 28  # type: ignore[arg-type]
    adjusted = cli_ok(
        "storm-compliance",
        "rainfall-adjusted",
        "--plant",
        "NORTH",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
    )
    assert adjusted["spills_per_100mm"] == 1.7857  # type: ignore[index]
    summary = cli(
        "storm-compliance",
        "summary",
        "--plant",
        "NORTH",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
    )
    assert summary[0] == 1
    trend = cli_ok("storm-compliance", "trend", "--plant", "NORTH")
    assert trend["total_spills"] == 1  # type: ignore[index]
    compared = cli_ok(
        "storm-compliance", "compare", "--since", "2026-02-01", "--until", "2026-02-28"
    )
    assert compared["best_rainfall_adjusted"] == "NORTH"  # type: ignore[index]
    catchments = cli_ok(
        "storm-compliance",
        "catchment-compare",
        "--plant",
        "NORTH",
        "--since",
        "2026-02-01",
        "--until",
        "2026-02-28",
    )
    assert catchments["best_catchment"] == "NE"  # type: ignore[index]
    code, payload = cli("storm-compliance", "year-on-year", "--plant", "NORTH", "--year", "2026")
    assert code == 1
    assert payload["spills_delta"] == 1  # type: ignore[index]
    cli_ok(
        "storm-compliance",
        "investigation-open",
        "INV1",
        "--overflow",
        "OV4",
        "--opened-on",
        "2026-02-10",
        "--due-on",
        "2026-02-20",
        "--owner",
        "sam",
    )
    shown = cli_ok("storm-compliance", "investigation-show", "INV1", "--as-of", "2026-02-15")
    assert shown["overdue"] is False  # type: ignore[index]
    moved = cli_ok("storm-compliance", "investigation-status", "INV1", "investigating")
    assert moved["status"] == "investigating"  # type: ignore[index]
    code, payload = cli("storm-compliance", "investigation-list", "--as-of", "2026-03-01")
    assert code == 1
    cli_ok(
        "storm-compliance",
        "period-add",
        "RET1",
        "--plant",
        "NORTH",
        "--kind",
        "monthly",
        "--period-start",
        "2026-02-01",
        "--period-end",
        "2026-02-28",
        "--due-on",
        "2026-03-31",
    )
    assert cli_ok("storm-compliance", "period-list", "--plant", "NORTH")
    code, payload = cli("storm-compliance", "period-show", "RET1")
    assert code == 1
    code, payload = cli("storm-compliance", "period-supersede", "RET1", "--note", "redo")
    assert code == 1
    assert payload["status"] == "superseded"  # type: ignore[index]
    text_code = main(["--db", db, "--actor", "alice", "storm-compliance", "target-show", "TNE"])
    assert text_code == 0
    assert "TNE" in capsys.readouterr().out
