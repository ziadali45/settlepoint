"""Sediment and DBP CLI: exits, JSON payloads, text, round-trips."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from settlepoint import csv_export, transfer
from settlepoint.cli import main
from settlepoint.store import SCHEMA_VERSION, Store
from tests.conftest import ACTOR, CliRunner
from tests.test_dbp import seed_results
from tests.test_flushing import seed_network
from tests.test_sediment_mgmt import seed_campaigns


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


_SPECIES = (
    "--chloroform {c} --bromodichloromethane {b} --dibromochloromethane {d}"
    " --bromoform {f} --monochloroacetic {m} --dichloroacetic {dc}"
    " --trichloroacetic {t} --monobromoacetic {mb} --dibromoacetic {db}"
)


def test_dbp_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    location = _ok(
        cli_ok,
        "dbp location-add LOC1 --plant NORTH --name Effluent --kind effluent --interval-days 90",
    )
    assert location["status"] == "active"
    assert _ok(cli_ok, "dbp location-list --plant NORTH")[0]["code"] == "LOC1"
    good = _SPECIES.format(c=30, b=15, d=7.5, f=7.5, m=10, dc=15, t=10, mb=2.5, db=2.5)
    result = _ok(
        cli_ok,
        f"dbp result-add R1 --location LOC1 --sampled-on 2025-02-01 {good}"
        " --dose-mg-l 2 --residual-mg-l 1 --toc-mg-l 4",
    )
    assert result["tthm_ug_l"] == 60.0
    assert result["haa5_ug_l"] == 40.0
    bad = _SPECIES.format(c=50, b=25, d=12.5, f=12.5, m=17.5, dc=26.25, t=17.5, mb=4.375, db=4.375)
    code, exceed = _run(
        cli,
        f"dbp result-add R2 --location LOC1 --sampled-on 2025-05-01 {bad}"
        " --dose-mg-l 4 --residual-mg-l 2 --toc-mg-l 8",
    )
    assert code == 1
    assert exceed["problems"] == ["tthm_above_limit", "haa5_above_limit"]
    assert len(_ok(cli_ok, "dbp result-list --location LOC1")) == 2
    code, average = _run(cli, "dbp lraa --location LOC1 --as-of 2025-06-01")
    assert code == 1
    assert average["tthm_lraa_ug_l"] == 80.0
    assert average["partial"] is True
    code, formation = _run(cli, "dbp formation --plant NORTH --since 2025-01-01 --until 2025-12-31")
    assert code == 1
    assert formation["partial"] is True
    _ok(
        cli_ok,
        "dbp investigation-add INV1 --location LOC1 --opened-on 2025-05-10"
        " --trigger result_exceedance --owner sam",
    )
    assert _ok(cli_ok, "dbp investigation-list --plant NORTH")[0]["code"] == "INV1"
    _ok(cli_ok, "dbp investigation-status INV1 investigating")
    code, payload = _run(cli, "dbp investigation-status INV1 closed")
    assert code == 2
    assert payload["error"] == "invalid_input"
    closed = _ok(
        cli_ok,
        "dbp investigation-status INV1 closed --resolution dose-trimmed --closed-on 2025-06-01",
    )
    assert closed["status"] == "closed"
    code, summary = _run(cli, "dbp summary --plant NORTH --since 2025-01-01 --until 2025-12-31")
    assert code == 1
    assert summary["exceedance_results"] == 1
    code, trend = _run(cli, "dbp trend --plant NORTH")
    assert code == 1
    assert trend["months"][1]["max_tthm_ug_l"] == 100.0
    compared = _ok(cli_ok, "dbp compare --since 2025-01-01 --until 2025-12-31")
    assert compared["best_plant"] == "NORTH"
    code, watch = _run(cli, "dbp watchlist --as-of 2026-03-01")
    assert code == 1
    assert "result_overdue" in watch["locations"][0]["reasons"]
    code, suspended = _run(cli, "dbp location-status LOC1 suspended")
    assert code == 1
    assert suspended["status"] == "suspended"


def test_sediment_dbp_text_mode(db: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", db, "--actor", ACTOR, "dbp", "location-list"]) == 0
    assert capsys.readouterr().out.strip()


def test_sediment_dbp_export_import_csv(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    seed_network(store)
    seed_campaigns(store)
    seed_results(store)
    bundle = transfer.export_bundle(store)
    assert bundle["schema_version"] == SCHEMA_VERSION
    assert len(bundle["data"]["sediment_campaigns"]) == 2
    assert len(bundle["data"]["sediment_surveys"]) == 4
    assert len(bundle["data"]["dbp_locations"]) == 1
    assert len(bundle["data"]["dbp_results"]) == 4
    with Store(tmp_path / "imported.db") as other:
        result = transfer.import_bundle(other, ACTOR, bundle)
        assert result["failure_count"] == 0
        assert result["imported"]["sediment_surveys"] == 4
        assert result["imported"]["dbp_results"] == 4
    expected = {
        "sediment_surveys": 4,
        "cleansing_package_items": 0,
        "dbp_results": 4,
        "dbp_investigations": 0,
    }
    for dataset, rows in expected.items():
        exported = csv_export.export_csv(store, dataset, tmp_path / f"{dataset}.csv")
        assert exported["rows"] == rows
    filtered = csv_export.export_csv(
        store, "dbp_results", tmp_path / "filtered.csv", "NORTH", "2025-06-01", "2025-12-31"
    )
    assert filtered["rows"] == 2
