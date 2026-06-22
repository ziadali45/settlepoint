"""Rehabilitation CLI: exits, JSON payloads, CSV and transfer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint import csv_export, transfer, transfer_import
from settlepoint.store import SCHEMA_VERSION, Store
from tests.conftest import CliRunner


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def _seed(cli_ok: CliRunner) -> None:
    for command in (
        "catchment add NE --plant NORTH NorthEast --area-ha 100 --population-equivalent 42000",
        "manhole add MH1 --catchment NE --depth-m 3 --cover-level-m 52.2 --invert-level-m 49.2",
        "manhole add MH2 --catchment NE --depth-m 3 --cover-level-m 51.4 --invert-level-m 48.4",
        "manhole add MH3 --catchment NE --depth-m 3 --cover-level-m 50.9 --invert-level-m 47.9",
        "pipe add P1 --upstream MH1 --downstream MH2 --diameter-mm 600"
        " --length-m 100 --material clay",
        "pipe add P2 --upstream MH2 --downstream MH3 --diameter-mm 375"
        " --length-m 80 --material concrete",
        "inspection add I1 --pipe P1 --inspected-on 2026-01-10 --method cctv"
        " --condition-grade 5 --inspector sam",
        "inspection add I2 --pipe P2 --inspected-on 2026-01-10 --method cctv"
        " --condition-grade 4 --inspector sam",
    ):
        _ok(cli_ok, command)


def test_rehab_cli_lifecycle(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed(cli_ok)
    code, assessed = _run(cli, "rehab candidate-assess --pipe P2 --as-of 2026-02-01")
    assert code == 1  # critical band
    assert assessed["score"] == 73.75
    code, candidate = _run(cli, "rehab candidate-add C2 --pipe P2 --assessed-on 2026-02-01")
    assert code == 1
    assert candidate["recommended_method"] == "lining"
    _run(cli, "rehab candidate-add C1 --pipe P1 --assessed-on 2026-02-01")
    assert _ok(cli_ok, "rehab candidate-list --catchment NE")[0]["pipe_code"] == "P2"
    assert _ok(cli_ok, "rehab candidate-show C2")["code"] == "C2"
    ranking = _ok(cli_ok, "rehab ranking --catchment NE --as-of 2026-02-02")
    assert [row["pipe_code"] for row in ranking["candidates"]] == ["P2", "P1"]
    programme = _ok(
        cli_ok,
        "rehab programme-add PROG --catchment NE --name Rehab2026 --budget-year 2026"
        " --budget 300000.00 --starts-on 2026-01-01 --ends-on 2026-12-31 --min-score 50",
    )
    assert programme["status"] == "draft"
    code, shown = _run(cli, "rehab programme-show PROG")
    assert code == 1  # ungenerated is partial
    assert shown["partial"] is True
    code, generated = _run(cli, "rehab programme-generate PROG --generated-on 2026-02-15")
    assert code == 1  # P1 deferred over the envelope
    assert generated["selected"][0]["scheme_code"] == "PROG-P2"
    assert generated["deferred"][0]["pipe_code"] == "P1"
    assert _ok(cli_ok, "rehab programme-list --catchment NE")[0]["code"] == "PROG"
    assert _ok(cli_ok, "rehab programme-status PROG approved")["status"] == "approved"
    assert _ok(cli_ok, "rehab scheme-list --programme PROG")[0]["code"] == "PROG-P2"
    assert _ok(cli_ok, "rehab scheme-show PROG-P2")["selected_method"] == "lining"
    options = _ok(cli_ok, "rehab options --scheme PROG-P2")
    assert {row["method"] for row in options} == {"patch", "lining", "replacement"}
    assert _ok(cli_ok, "rehab scheme-status PROG-P2 approved")["status"] == "approved"
    scheduled = _ok(
        cli_ok,
        "rehab scheme-status PROG-P2 scheduled"
        " --planned-start-on 2026-04-01 --planned-end-on 2026-05-01",
    )
    assert scheduled["status"] == "scheduled"
    delivered = _ok(
        cli_ok,
        "rehab scheme-status PROG-P2 delivered --delivered-on 2026-04-20 --actual-cost 61000.00",
    )
    assert delivered["actual_cost_cents"] == 6_100_000
    code, watch = _run(cli, "rehab watchlist --catchment NE --as-of 2026-04-21")
    assert code == 1
    assert watch["schemes"][0]["reasons"] == ["delivered_unverified"]
    code, failing = _run(
        cli,
        "rehab verify-add V1 --scheme PROG-P2 --verified-on 2026-04-25"
        " --method cctv --post-condition-grade 3",
    )
    assert code == 1
    assert failing["passed"] is False
    passing = _ok(
        cli_ok,
        "rehab verify-add V2 --scheme PROG-P2 --verified-on 2026-05-02"
        " --method cctv --post-condition-grade 2",
    )
    assert passing["passed"] is True
    assert _ok(cli_ok, "rehab scheme-status PROG-P2 verified")["status"] == "verified"
    benefit = _ok(
        cli_ok,
        "rehab benefit-add B1 --scheme PROG-P2 --measured-on 2026-06-01"
        " --infiltration-before-l-s 4 --infiltration-after-l-s 1",
    )
    assert benefit["collapses_avoided"] == 0.092
    benefits = _ok(cli_ok, "rehab benefits --catchment NE")
    assert benefits["infiltration_reduction_l_s"] == 3.0
    summary = _ok(cli_ok, "rehab summary --catchment NE --since 2026-01-01 --until 2026-12-31")
    assert summary["by_status"] == {"verified": 1}
    assert _ok(cli_ok, "rehab trend --catchment NE")["months"][0]["month"] == "2026-06"
    compared = _ok(cli_ok, "rehab compare --since 2026-01-01 --until 2026-12-31")
    assert compared["best_catchment"] == "NE"


def test_rehab_csv_and_transfer(cli_ok: CliRunner, cli: CliRunner, db: str, tmp_path: Path) -> None:
    _seed(cli_ok)
    _run(cli, "rehab candidate-add C2 --pipe P2 --assessed-on 2026-02-01")
    scheme = _ok(cli_ok, "rehab scheme-add SCH --candidate C2")
    assert scheme["status"] == "proposed"
    seeded = _ok(cli_ok, "rehab option-seed --scheme SCH")
    assert len(seeded) == 3
    code, added = _run(cli, "rehab scheme-show SCH")
    assert code == 1
    assert added["partial"] is True
    selected = _ok(cli_ok, "rehab option-select --scheme SCH --method lining")
    assert selected["selected_method"] == "lining"
    _run(cli, "rehab candidate-add C1 --pipe P1 --assessed-on 2026-02-01")
    _ok(cli_ok, "rehab scheme-add SCH1 --candidate C1 --method replacement")
    options = _ok(
        cli_ok,
        "rehab option-add --scheme SCH1 --method replacement"
        " --estimated-cost 240000.00 --design-life-years 100 --disruption 4",
    )
    assert options[0]["estimated_cost_cents"] == 24_000_000
    with Store(db) as store:
        for dataset in ("rehab_candidates", "rehab_schemes", "rehab_benefits"):
            result = csv_export.export_csv(store, dataset, tmp_path / f"{dataset}.csv")
            assert result["dataset"] == dataset
        bundle = transfer.export_bundle(store)
        assert bundle["schema_version"] == SCHEMA_VERSION
        assert len(bundle["data"]["rehab_candidates"]) == 2
        assert len(bundle["data"]["rehab_method_options"]) == 4
    with Store(tmp_path / "imported.db") as imported:
        result = transfer_import.import_bundle(imported, "alice", bundle)
        assert result["partial"] is False
        assert imported.schema_version() == SCHEMA_VERSION
