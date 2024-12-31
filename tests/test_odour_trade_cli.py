"""Dispersion and trade-risk CLI: exits, payloads, refusals."""

from __future__ import annotations

from tests.conftest import CliRunner


def _a(text: str) -> list[str]:
    return text.split()


def _seed_dispersion(cli_ok: CliRunner) -> None:
    cli_ok(
        *_a("dispersion source-add INLET --plant NORTH --name Inlet"),
        *_a("--kind inlet_works --emission-rate-ou-s 10000 --area-m2 200 --h2s-mg-s 50"),
    )
    cli_ok(
        *_a("dispersion receptor-add HOUSES --plant NORTH --name Houses"),
        *_a("--kind residential --distance-m 500 --bearing-deg 90 --threshold-ou-m3 0.5"),
    )
    cli_ok(
        *_a("dispersion scenario-add WEST --plant NORTH --name West"),
        *_a("--wind-speed-m-s 2 --wind-from-deg 270 --stability-class d --frequency-pct 20"),
    )


def test_dispersion_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed_dispersion(cli_ok)
    code, run = cli(
        *_a("dispersion run R1 --source INLET --receptor HOUSES"),
        *_a("--scenario WEST --run-on 2026-03-01"),
    )
    assert code == 1
    assert run["predicted_ou_m3"] == 0.6631
    assert run["exceeds_threshold"] is True
    assert cli_ok("dispersion", "runs", "--plant", "NORTH")[0]["code"] == "R1"
    assert cli_ok("dispersion", "source-show", "INLET")["exceeding_runs"] == 1
    cli_ok(
        *_a("dispersion mitigation-add COVER --source INLET --kind cover"),
        *_a("--efficiency-pct 75 --cost 12000.50"),
    )
    compared = cli_ok(*_a("dispersion mitigation-compare --run R1 --mitigation COVER"))
    assert compared["after_ou_m3"] == 0.1658
    code, summary = cli(
        *_a("dispersion summary --plant NORTH"), *_a("--since 2026-03-01 --until 2026-03-31")
    )
    assert code == 1
    assert summary["exceeding_runs"] == 1
    assert cli_ok("dispersion", "trend", "--plant", "NORTH")["months"][0]["runs"] == 1
    code, payload = cli(
        *_a("dispersion run R2 --source INLET --receptor HOUSES"),
        *_a("--scenario WEST --run-on not-a-date"),
    )
    assert code == 2
    assert payload["error"] == "invalid_input"


def test_trade_risk_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok("customer", "add", "ACME", "Acme Chemicals")
    cli_ok(
        *_a("consent add CONS1 --customer ACME --plant NORTH"),
        *_a("--issued-on 2026-01-01 --expires-on 2027-01-01 --max-daily-flow-m3 250"),
    )
    cli_ok("consent", "discharge", "CONS1", "2026-02-01", "100")
    code, discharge = cli("consent", "discharge", "CONS1", "2026-02-02", "300")
    assert code == 1
    assert discharge["over_limit"] is True
    code, assessed = cli(
        *_a("trade-risk assess A1 --consent CONS1 --assessed-on 2026-03-01"),
        *_a("--toxic-count 1 --inhibitory-count 1 --spill-count 1 --spill-volume-m3 2"),
    )
    # cv 0.5 -> 12.5, substances 15, one flow breach -> 6, spills 7.
    assert assessed["total_score"] == 40.5
    assert assessed["band"] == "moderate"
    assert code == 0
    assert cli_ok("trade-risk", "show", "A1")["next_inspection_on"] == "2026-08-28"
    assert cli_ok("trade-risk", "history", "--consent", "CONS1")["latest_score"] == 40.5
    code, watch = cli("trade-risk", "watchlist", "--min-score", "40")
    assert code == 1
    assert watch["entries"][0]["code"] == "A1"
    code, due = cli("trade-risk", "due", "--as-of", "2026-09-01")
    assert code == 1
    assert due["due"][0]["days_overdue"] == 4
    cli_ok(
        *_a("trade-risk inspection-add I1 --assessment A1"),
        *_a("--inspected-on 2026-09-02 --outcome advisory"),
    )
    assert cli_ok("trade-risk", "due", "--as-of", "2026-09-03")["due"] == []
    summary = cli_ok(
        *_a("trade-risk summary --plant NORTH"), *_a("--since 2026-03-01 --until 2026-03-31")
    )
    assert summary["mean_score"] == 40.5
