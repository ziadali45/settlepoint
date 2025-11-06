"""Toxicity CLI: exits, JSON payloads, text, CSV and transfer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from settlepoint import csv_export, transfer
from settlepoint.cli import main
from settlepoint.permissions import required_role
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner
from tests.test_toxicity_reports import _seed_two_plants


def _ok(cli_ok: CliRunner, command: str) -> Any:
    return cli_ok(*command.split())


def _run(cli: CliRunner, command: str) -> tuple[int, Any]:
    return cli(*command.split())


def _seed_cli(cli_ok: CliRunner) -> None:
    _ok(
        cli_ok,
        "toxicity programme-add WET1 --plant NORTH --name Acute --species daphnia_magna"
        " --test-kind acute --endpoint survival --interval-days 90 --tu-limit 2",
    )
    _ok(
        cli_ok,
        "toxicity test-add T1 --programme WET1 --sampled-on 2026-03-01"
        " --started-on 2026-03-02 --laboratory Lab --control-survival-pct 96",
    )
    for effluent, mean in ((0, 100), (6.25, 95), (12.5, 90), (25, 80), (50, 60), (100, 20)):
        _ok(
            cli_ok,
            f"toxicity dilution-add --test T1 --effluent-pct {effluent}"
            f" --replicates 4 --mean-response {mean} --sd-response 5",
        )


def test_toxicity_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_cli(cli_ok)
    assert _ok(cli_ok, "toxicity programme-list --plant NORTH")[0]["code"] == "WET1"
    assert _ok(cli_ok, "toxicity programme-show WET1")["tests"] == 1
    species = _ok(cli_ok, "toxicity species")
    assert species["test_kinds"] == ["acute", "chronic"]
    assert _ok(cli_ok, "toxicity test-list --plant NORTH")[0]["code"] == "T1"
    assert _ok(cli_ok, "toxicity test-show T1")["dilutions"] == 6
    dilutions = _ok(cli_ok, "toxicity dilution-list --test T1")
    assert [d["effluent_pct"] for d in dilutions] == [0.0, 6.25, 12.5, 25.0, 50.0, 100.0]
    evaluated = _ok(cli_ok, "toxicity evaluate T1")
    assert evaluated["lc50_pct"] == 62.5
    assert evaluated["toxic_units"] == 1.6
    assert evaluated["compliant"] is True
    compliance = _ok(cli_ok, "toxicity compliance --programme WET1 --as-of 2026-03-31")
    assert compliance["compliant"] is True
    history = _ok(cli_ok, "toxicity history --programme WET1")
    assert history["tests"][0]["noec_pct"] == 12.5
    assert _ok(cli_ok, "toxicity exceedances --plant NORTH")["count"] == 0
    assert _ok(cli_ok, "toxicity invalid --plant NORTH")["count"] == 0
    assert _ok(cli_ok, "toxicity due --plant NORTH --as-of 2026-03-31")["due"] == []
    summary = _ok(cli_ok, "toxicity summary --plant NORTH --since 2026-03-01 --until 2026-03-31")
    assert summary["max_toxic_units"] == 1.6
    trend = _ok(cli_ok, "toxicity trend --plant NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    compared = _ok(cli_ok, "toxicity compare --since 2026-03-01 --until 2026-03-31")
    assert compared["best_plant"] == "NORTH"
    code, watch = _run(cli, "toxicity watchlist --as-of 2026-06-15")
    assert code == 1
    assert watch["programmes"][0]["reasons"] == [
        "toxic_units_near_or_above_limit",
        "programme_test_overdue",
    ]
    code, due = _run(cli, "toxicity due --plant NORTH --as-of 2026-06-15")
    assert code == 1
    assert due["overdue"] == 1


def test_toxicity_cli_mutations_and_errors(
    cli_ok: CliRunner, cli: CliRunner, db: str, capsys: Any
) -> None:
    _seed_cli(cli_ok)
    limited = _ok(
        cli_ok, "toxicity programme-limit WET1 --tu-limit 1 --control-min-survival-pct 90"
    )
    assert limited["tu_limit"] == 1.0
    code, evaluated = _run(cli, "toxicity evaluate T1")
    assert code == 1
    assert evaluated["problems"] == ["toxic_units_above_limit"]
    code, exceeded = _run(cli, "toxicity exceedances --plant NORTH")
    assert code == 1
    assert exceeded["count"] == 1
    retest = _ok(
        cli_ok,
        "toxicity retest-add R1 --test T1 --requested-on 2026-03-05"
        " --reason limit_exceedance --owner sam",
    )
    assert retest["status"] == "open"
    assert _ok(cli_ok, "toxicity retest-list --plant NORTH")[0]["code"] == "R1"
    assert _ok(cli_ok, "toxicity retest-show R1")["test_code"] == "T1"
    scheduled = _ok(cli_ok, "toxicity retest-status R1 scheduled --due-on 2026-03-20")
    assert scheduled["due_on"] == "2026-03-20"
    _ok(
        cli_ok,
        "toxicity test-add T2 --programme WET1 --sampled-on 2026-03-15"
        " --started-on 2026-03-15 --laboratory Lab --control-survival-pct 96",
    )
    complete = _ok(
        cli_ok, "toxicity retest-status R1 complete --replacement-test T2 --completed-on 2026-03-16"
    )
    assert complete["status"] == "complete"
    code, suspended = _run(cli, "toxicity programme-status WET1 suspended")
    assert code == 1
    assert suspended["status"] == "suspended"
    assert _ok(cli_ok, "toxicity programme-status WET1 active")["status"] == "active"
    code, voided = _run(cli, "toxicity test-void T2 --reason spilled")
    assert code == 1
    assert voided["status"] == "voided"
    code, shown = _run(cli, "toxicity test-show T2")
    assert code == 1
    assert shown["void_reason"] == "spilled"
    code, payload = _run(
        cli,
        "toxicity programme-add WET9 --plant NORTH --name Bad"
        " --species daphnia_magna --test-kind chronic --endpoint survival"
        " --interval-days 90 --tu-limit 2",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    code, payload = _run(cli, "toxicity evaluate NOPE")
    assert code == 2
    assert payload["error"] == "not_found"
    assert required_role("toxicity_evaluate") == "viewer"
    assert required_role("toxicity_test_add") == "operator"
    assert required_role("toxicity_programme_limit") == "supervisor"
    assert required_role("toxicity_test_void") == "supervisor"
    assert main(["--db", db, "--actor", ACTOR, "toxicity", "evaluate", "T1"]) == 1
    text = capsys.readouterr().out
    assert "toxic_units" in text
    assert "1.6" in text


def test_toxicity_csv_and_transfer(store: Store, plant: dict[str, object], tmp_path: Path) -> None:
    _seed_two_plants(store)
    for dataset, marker in (
        ("toxicity_tests", "NORTH,WET1,T1,2026-03-01"),
        ("toxicity_dilutions", "NORTH,WET1,T1,2026-03-01,100.0,4,20.0,5.0"),
        ("toxicity_retests", "NORTH,WET1,T2,R1,2026-04-03,invalid_test,sam"),
    ):
        target = tmp_path / f"{dataset}.csv"
        result = csv_export.export_csv(
            store, dataset, target, plant_code="NORTH", since="2026-03-01"
        )
        assert result["rows"] >= 1
        assert marker in target.read_text(encoding="utf-8")
    bundle = transfer.export_bundle(store)
    assert bundle["schema_version"] == 98
    assert len(bundle["data"]["toxicity_programmes"]) == 2
    assert len(bundle["data"]["toxicity_tests"]) == 3
    assert len(bundle["data"]["toxicity_dilutions"]) == 16
    assert len(bundle["data"]["toxicity_retests"]) == 1
    with Store(tmp_path / "imported.db") as imported:
        result = transfer.import_bundle(imported, ACTOR, bundle)
        assert result["failure_count"] == 0
        assert result["imported"]["toxicity_tests"] == 3
        assert result["imported"]["toxicity_dilutions"] == 16
        assert imported.schema_version() == 98
