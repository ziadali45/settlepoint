"""Valorisation CLI: exits, JSON payloads, refusals, text mode."""

from __future__ import annotations

import pytest

from settlepoint.cli import main
from tests.conftest import ACTOR, CliRunner


def _seed(cli_ok: CliRunner) -> None:
    cli_ok(
        "valorisation",
        "outlet-add",
        "AGG",
        "--plant",
        "NORTH",
        "--name",
        "Aggregate Co",
        "--route",
        "aggregate_reuse",
        "--distance-km",
        "10",
        "--monthly-capacity-tonnes",
        "100",
        "--revenue-per-tonne",
        "12.00",
        "--avoided-landfill-per-tonne",
        "40.00",
        "--haul-per-tonne-km",
        "0.10",
    )
    cli_ok(
        "valorisation",
        "batch-add",
        "B1",
        "--plant",
        "NORTH",
        "--material",
        "washed_grit",
        "--produced-on",
        "2026-03-01",
        "--inlet-wet-tonnes",
        "100",
        "--washed-product-tonnes",
        "70",
        "--rejects-tonnes",
        "20",
        "--moisture-pct",
        "10",
        "--organic-pct",
        "2",
        "--contamination-pct",
        "0.5",
    )


def test_valorisation_cli(
    cli_ok: CliRunner, cli: CliRunner, db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _seed(cli_ok)
    check = cli_ok("valorisation", "route-check", "--batch", "B1", "--outlet", "AGG")
    assert check["eligible"] is True
    dispatch = cli_ok(
        "valorisation",
        "dispatch-add",
        "D1",
        "--batch",
        "B1",
        "--outlet",
        "AGG",
        "--dispatched-on",
        "2026-03-05",
        "--wet-tonnes",
        "50",
    )
    assert dispatch["net_cents"] == 50 * (1200 + 4000 - 100)
    summary = cli_ok(
        "valorisation",
        "summary",
        "--plant",
        "NORTH",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    assert summary["diversion_pct"] == 100.0
    assert cli_ok("valorisation", "batch-list", "--plant", "NORTH")[0]["grade"] == "A"
    assert cli_ok("valorisation", "outlet-show", "AGG")["accepted_tonnes"] == 50.0
    assert cli_ok("valorisation", "dispatches", "--plant", "NORTH")[0]["code"] == "D1"
    assert cli_ok("valorisation", "trend", "--plant", "NORTH")["best_month"] == "2026-03"
    assert main(["--db", db, "--actor", ACTOR, "valorisation", "batch-show", "B1"]) == 0
    assert "B1" in capsys.readouterr().out
    code, payload = cli(
        "valorisation",
        "dispatch-add",
        "D2",
        "--batch",
        "B1",
        "--outlet",
        "AGG",
        "--dispatched-on",
        "2026-03-06",
        "--wet-tonnes",
        "30",
    )
    assert code == 2
    assert payload["error"] == "conflict"
    code, payload = cli("valorisation", "batch-show", "NOPE")
    assert code == 2
    assert payload["error"] == "not_found"
