"""Lab capacity and method CLI: exits, JSON payloads, round-trips."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint import csv_export, lab_capacity, lab_methods, lab_uncertainty, transfer
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def test_lab_capacity_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _ok(
        cli_ok,
        "lab-capacity resource-add BENCH1 --plant NORTH --name Bench"
        " --kind bench --method-group nutrients --daily-capacity 10",
    )
    _ok(cli_ok, "lab-capacity analyst-add ANA2 --plant NORTH --name Ben --daily-capacity 1")
    _ok(
        cli_ok,
        "lab-capacity analyst-skill --analyst ANA2 --method-group nutrients"
        " --proficiency 2 --certified-on 2026-01-01",
    )
    for index in range(3):
        _ok(
            cli_ok,
            f"schedule add S{index} --plant NORTH --point effluent"
            " --parameter ammonia_n --frequency-days 1 --starts-on 2026-03-01",
        )
    code, forecast = _run(
        cli, "lab-capacity forecast --plant NORTH --since 2026-03-01 --until 2026-03-07"
    )
    assert code == 1
    assert forecast["excess_samples"] == 14  # type: ignore[index]
    assert forecast["bottleneck_group"] == "nutrients"  # type: ignore[index]
    code, cost = _run(
        cli,
        "lab-capacity cost-compare --plant NORTH --since 2026-03-01"
        " --until 2026-03-07 --overtime-per-sample 2.00"
        " --outsource-per-sample 5.00",
    )
    assert code == 1
    assert cost["recommendation"] == "overtime"  # type: ignore[index]
    assert cost["overtime_total_cents"] == 2800  # type: ignore[index]
    what_if = _ok(
        cli_ok,
        "lab-capacity what-if --plant NORTH --since 2026-03-01"
        " --until 2026-03-07 --method-group nutrients"
        " --add-analyst-capacity 2",
    )
    assert what_if["excess_after"] == 0  # type: ignore[index]
    code, day = _run(
        cli,
        "lab-capacity day-record D1 --plant NORTH"
        " --method-group nutrients --day 2026-03-02"
        " --demand-samples 50 --completed-samples 40"
        " --backlog-samples 10 --overtime-cost 120.00",
    )
    assert code == 1
    assert day["completion_pct"] == 80.0  # type: ignore[index]
    shown = _ok(cli_ok, "lab-capacity resource-show BENCH1")
    assert shown["daily_capacity"] == 10  # type: ignore[index]
    analysts = _ok(cli_ok, "lab-capacity analyst-list --plant NORTH")
    assert analysts[0]["code"] == "ANA2"  # type: ignore[index]
    code, payload = _run(
        cli, "lab-capacity forecast --plant NORTH --since 2026-03-07 --until 2026-03-01"
    )
    assert code == 2
    assert payload["error"] == "invalid_input"  # type: ignore[index]


def test_lab_method_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _ok(
        cli_ok,
        "lab-method method-add M1 --plant NORTH --name Ammonia"
        " --parameter ammonia_n --technique colorimetry"
        " --reporting-limit 0.05 --qc-target 10 --qc-sd 0.5"
        " --last-reviewed-on 2026-01-01",
    )
    study = _ok(
        cli_ok,
        "lab-method study-add ST1 --method M1 --studied-on 2026-02-01"
        " --kind recovery --recovery-pct 98",
    )
    assert study["verdict"] == "pass"  # type: ignore[index]
    code, weak = _run(
        cli,
        "lab-method study-add ST2 --method M1"
        " --studied-on 2026-02-02 --kind precision --rsd-pct 14",
    )
    assert code == 1
    assert weak["problems"] == ["rsd_above_maximum"]  # type: ignore[index]
    _ok(
        cli_ok, "lab-method budget-add U1 --method M1 --assessed-on 2026-02-03 --measurand-value 10"
    )
    _ok(
        cli_ok,
        "lab-method component-add --budget U1 --name repeatability"
        " --distribution normal --input-value 0.3",
    )
    budget = _ok(
        cli_ok,
        "lab-method component-add --budget U1 --name calibration"
        " --distribution normal --input-value 0.4",
    )
    assert budget["expanded_uncertainty"] == 1.0  # type: ignore[index]
    shown = _ok(cli_ok, "lab-method budget-show U1")
    assert shown["combined_uncertainty"] == 0.5  # type: ignore[index]
    status = _ok(cli_ok, "lab-method method-status M1 validated")
    assert status["status"] == "validated"  # type: ignore[index]
    status = _ok(cli_ok, "lab-method method-status M1 approved")
    assert status["status"] == "approved"  # type: ignore[index]
    code, qc = _run(
        cli, "lab-method qc-add Q1 --method M1 --measured-on 2026-02-04 --measured-value 12"
    )
    assert code == 1
    assert qc["rules"] == ["1_3s"]  # type: ignore[index]
    code, chart = _run(cli, "lab-method qc-chart --method M1")
    assert code == 1
    assert chart["rejects"] == 1  # type: ignore[index]
    code, summary = _run(
        cli, "lab-method summary --plant NORTH --since 2026-02-01 --until 2026-02-28"
    )
    assert code == 1
    assert summary["failing_studies"] == 1  # type: ignore[index]


def test_lab_export_import_csv_round_trip(
    store: Store, plant: dict[str, object], tmp_path: Path
) -> None:
    lab_capacity.create_resource(store, ACTOR, "BENCH1", "NORTH", "Bench", "bench", "nutrients", 10)
    lab_capacity.record_capacity_day(
        store, ACTOR, "D1", "NORTH", "nutrients", "2026-03-02", 50, 40, 10
    )
    lab_methods.create_method(
        store, ACTOR, "M1", "NORTH", "Ammonia", "ammonia_n", "colorimetry", 0.05, 10.0, 0.5
    )
    lab_methods.record_study(
        store, ACTOR, "ST1", "M1", "2026-02-01", "recovery", study_recovery_pct=98.0
    )
    lab_uncertainty.record_qc(store, ACTOR, "Q1", "M1", "2026-02-02", 10.1)
    bundle = transfer.export_bundle(store)
    assert bundle["data"]["lab_resources"][0]["code"] == "BENCH1"
    assert bundle["data"]["lab_methods"][0]["code"] == "M1"
    with Store(tmp_path / "imported.db") as other:
        result = transfer.import_bundle(other, ACTOR, bundle)
        assert result["failure_count"] == 0
        assert result["imported"]["lab_capacity_days"] == 1
        assert result["imported"]["lab_validation_studies"] == 1
        assert result["imported"]["lab_qc_results"] == 1
    for dataset in ("lab_capacity_days", "lab_validation_studies", "lab_qc_results"):
        exported = csv_export.export_csv(store, dataset, tmp_path / f"{dataset}.csv")
        assert exported["rows"] == 1
