"""Toxicity CLI: exits, JSON payloads, text, CSV and transfer."""

from __future__ import annotations

from typing import Any

from tests.conftest import CliRunner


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
