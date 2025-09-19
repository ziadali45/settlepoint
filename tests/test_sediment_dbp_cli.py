"""Sediment and DBP CLI: exits, JSON payloads, text, round-trips."""

from __future__ import annotations

from typing import Any

from tests.conftest import CliRunner


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def _seed_pipes(cli_ok: CliRunner) -> None:
    for command in (
        "catchment add NE --plant NORTH NorthEast --area-ha 100",
        "manhole add MH1 --catchment NE --depth-m 3.2 --cover-level-m 52.4 --invert-level-m 49.2",
        "manhole add MH2 --catchment NE --depth-m 3.4 --cover-level-m 51.8 --invert-level-m 48.4",
        "manhole add MH3 --catchment NE --depth-m 3.45 --cover-level-m 51.8 --invert-level-m 48.35",
        "pipe add P1 --upstream MH1 --downstream MH2 --diameter-mm 300"
        " --length-m 100 --material clay",
        "pipe add P2 --upstream MH2 --downstream MH3 --diameter-mm 200"
        " --length-m 50 --material pvc",
    ):
        _ok(cli_ok, command)


def test_sediment_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_pipes(cli_ok)
    campaign = _ok(
        cli_ok,
        "sediment campaign-add C1 --catchment NE --name Winter --starts-on 2025-01-01"
        " --ends-on 2025-01-31 --method sonar --target-pipes 2",
    )
    assert campaign["status"] == "planned"
    assert _ok(cli_ok, "sediment campaign-list --catchment NE")[0]["code"] == "C1"
    assert _ok(cli_ok, "sediment campaign-show C1")["code"] == "C1"
    assert _ok(cli_ok, "sediment campaign-status C1 active")["status"] == "active"
    survey = _ok(
        cli_ok,
        "sediment survey-add S1 --campaign C1 --pipe P1 --surveyed-on 2025-01-15"
        " --depth-mm 30 --grade 2 --surveyed-length-m 100",
    )
    assert survey["depth_pct_of_diameter"] == 10.0
    code, heavy = _run(
        cli,
        "sediment survey-add S2 --campaign C1 --pipe P2 --surveyed-on 2025-01-15"
        " --depth-mm 60 --grade 4 --surveyed-length-m 50",
    )
    assert code == 1
    assert heavy["band"] == "heavy"
    code, accumulation = _run(cli, "sediment accumulation --catchment NE --as-of 2025-02-01")
    assert code == 1
    assert accumulation["partial"] is True
    code, ranked = _run(cli, "sediment prioritise --catchment NE --as-of 2025-02-01")
    assert code == 1
    assert ranked["watch_pipes"] == ["P2"]
    assert ranked["pipes"][0]["priority_score"] == 61.0
    _ok(
        cli_ok,
        "sediment package-add PK1 --catchment NE --name Cleanse --planned-on 2025-02-10"
        " --method jetting --estimated-cost 1200.00 --crew-hours 8",
    )
    _ok(cli_ok, "sediment package-item-add --package PK1 --pipe P2 --sequence 1")
    code, package = _run(cli, "sediment package-show PK1")
    assert code == 1
    assert package["partial"] is True
    _ok(cli_ok, "sediment package-status PK1 scheduled")
    verified = _ok(
        cli_ok,
        "sediment verify --package PK1 --pipe P2 --verified-on 2025-02-11"
        " --after-depth-mm 10 --removed-kg 400",
    )
    assert verified["passed_items"] == 1
    _ok(cli_ok, "sediment package-status PK1 in_progress")
    assert _ok(cli_ok, "sediment package-status PK1 complete")["status"] == "complete"
    code, summary = _run(
        cli, "sediment summary --catchment NE --since 2025-01-01 --until 2025-01-31"
    )
    assert code == 1
    assert summary["heavy_surveys"] == 1
    assert _ok(cli_ok, "sediment trend --catchment NE")["months"][0]["month"] == "2025-01"
    compared = _ok(cli_ok, "sediment compare --since 2025-01-01 --until 2025-01-31")
    assert compared["best_catchment"] == "NE"
    code, watch = _run(cli, "sediment watchlist --catchment NE --as-of 2025-02-01")
    assert code == 1
    assert [p["pipe_code"] for p in watch["pipes"]] == ["P2"]
    code, payload = _run(
        cli,
        "sediment survey-add S9 --campaign C1 --pipe P1 --surveyed-on 2025-03-01"
        " --depth-mm 10 --grade 2 --surveyed-length-m 10",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
