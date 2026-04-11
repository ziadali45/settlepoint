"""Hydro-cal CLI: model, events, evaluation, exports, permissions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint.permissions import required_role
from tests.conftest import CliRunner


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def _seed(cli_ok: CliRunner) -> None:
    _ok(cli_ok, "catchment add NE --plant NORTH NorthEast --area-ha 100")
    _ok(
        cli_ok,
        "hydro-cal model-add M1 --catchment NE --name NEModel --version-label v1"
        " --software SWMM --roughness-basis calibrated --base-roughness-n 0.013"
        " --infiltration-mm-day 2 --runoff-coefficient 0.65 --built-on 2026-01-15"
        " --recal-interval-days 365",
    )
    _ok(cli_ok, "hydro-cal model-status M1 active")


def _event(cli_ok: CliRunner, code: str, kind: str, day: str) -> None:
    _ok(
        cli_ok,
        f"hydro-cal event-add {code} --model M1 --kind {kind} --monitor-code MON1"
        f" --monitor-kind flow --started-on {day} --ended-on {day} --rainfall-mm 12",
    )
    for hour, (observed, modelled) in enumerate(((10, 11), (30, 29), (50, 52), (30, 28), (12, 13))):
        _ok(
            cli_ok,
            f"hydro-cal point-add --event {code} --observed-at {day}T{hour:02d}:00:00Z"
            f" --observed-flow-l-s {observed} --modelled-flow-l-s {modelled}",
        )
    _ok(cli_ok, f"hydro-cal event-accept {code}")


def test_hydro_cal_cli_flow(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    _event(cli_ok, "CAL1", "calibration", "2026-02-01")
    _event(cli_ok, "VER1", "verification", "2026-03-01")
    assert _ok(cli_ok, "hydro-cal model-show M1")["accepted_calibrations"] == 1
    assert _ok(cli_ok, "hydro-cal model-list --plant NORTH")[0]["code"] == "M1"
    assert len(_ok(cli_ok, "hydro-cal event-list --model M1")) == 2
    assert _ok(cli_ok, "hydro-cal event-show CAL1")["points"] == 5
    assert len(_ok(cli_ok, "hydro-cal point-list --event CAL1")) == 5
    evaluated = _ok(cli_ok, "hydro-cal evaluate VER1")
    assert evaluated["grade"] == "A"
    assert evaluated["flow"]["nse"] > 0.9
    confidence = _ok(cli_ok, "hydro-cal confidence M1 --as-of 2026-06-01")
    assert confidence["grade_basis"] == "verification"
    catchment = _ok(cli_ok, "hydro-cal catchment-confidence NE --as-of 2026-06-01")
    assert catchment["grade"] == "A"
    assert _ok(cli_ok, "hydro-cal monitors --model M1")["monitors"][0]["events"] == 2
    summary = _ok(cli_ok, "hydro-cal summary --plant NORTH --as-of 2026-06-01")
    assert summary["grades"] == {"A": 1}
    assert _ok(cli_ok, "hydro-cal compare --as-of 2026-06-01")["best_model"] == "M1"
    code, due = _run(cli, "hydro-cal due --as-of 2027-03-01")
    assert code == 1 and due["count"] == 1
    code, watch = _run(cli, "hydro-cal watchlist --as-of 2027-03-01")
    assert code == 1 and watch["count"] == 1


def test_hydro_cal_cli_adjustment_and_recalibration(cli: CliRunner, cli_ok: CliRunner) -> None:
    _seed(cli_ok)
    _event(cli_ok, "CAL1", "calibration", "2026-02-01")
    _ok(
        cli_ok,
        "hydro-cal adjustment-add ADJ1 --model M1 --parameter roughness_n"
        " --scope catchment --before-value 0.013 --after-value 0.015"
        " --reason runs-fast --effective-on 2026-02-10 --event CAL1",
    )
    assert _ok(cli_ok, "hydro-cal adjustment-show ADJ1")["change_pct"] == 15.38
    assert len(_ok(cli_ok, "hydro-cal adjustment-list --model M1")) == 1
    _ok(cli_ok, "hydro-cal adjustment-status ADJ1 applied")
    assert _ok(cli_ok, "hydro-cal model-show M1")["base_roughness_n"] == 0.015
    _ok(
        cli_ok,
        "hydro-cal recalibration-add REC1 --model M1 --due-on 2027-02-01"
        " --reason interval --owner sam",
    )
    assert _ok(cli_ok, "hydro-cal recalibration-show REC1")["status"] == "open"
    assert len(_ok(cli_ok, "hydro-cal recalibration-list --model M1")) == 1
    done = _ok(cli_ok, "hydro-cal recalibration-status REC1 complete --completion-event CAL1")
    assert done["status"] == "complete"
    code, voided = _run(cli, "hydro-cal event-void CAL1 --reason bad-logger")
    assert code == 1 and voided["status"] == "voided"
    assert required_role("hydro_cal_evaluate") == "viewer"
    assert required_role("hydro_cal_model_add") == "operator"
    assert required_role("hydro_cal_adjustment_status") == "supervisor"


def test_hydro_cal_csv_and_transfer(cli_ok: CliRunner, tmp_path: Path) -> None:
    _seed(cli_ok)
    _event(cli_ok, "CAL1", "calibration", "2026-02-01")
    datasets = (
        "hydro_cal_models",
        "hydro_cal_events",
        "hydro_cal_points",
        "hydro_cal_adjustments",
        "hydro_cal_recalibrations",
    )
    for dataset in datasets:
        target = tmp_path / f"{dataset}.csv"
        payload = cli_ok("export-csv", dataset, str(target), "--plant", "NORTH")
        assert payload["dataset"] == dataset  # type: ignore[index]
        assert target.read_text(encoding="utf-8").splitlines()[0].startswith("plant_code")
    exported = cli_ok("export", str(tmp_path / "bundle.json"))
    assert exported["counts"]["hydro_cal_models"] == 1  # type: ignore[index]
    assert exported["counts"]["hydro_cal_points"] == 5  # type: ignore[index]
