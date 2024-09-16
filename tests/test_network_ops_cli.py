"""Flushing and fuel CLI: exit codes, JSON payloads and text mode."""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Any

import pytest

from settlepoint.cli import main
from tests.conftest import ACTOR, CliRunner


def as_dict(payload: object) -> dict[str, Any]:
    assert isinstance(payload, dict)
    return payload


def run_table(cli: CliRunner, commands: tuple[str, ...], exits: tuple[int, ...]) -> list[Any]:
    assert len(commands) == len(exits)
    payloads = []
    for args, expected in zip(commands, exits, strict=True):
        code, payload = cli(*shlex.split(args))
        assert code == expected, (args, payload)
        payloads.append(payload)
    return payloads


def test_flushing_cli(cli: CliRunner) -> None:
    payloads = run_table(
        cli,
        (
            "catchment add NE --plant NORTH 'North East' --area-ha 100",
            "manhole add MH1 --catchment NE --depth-m 3.2 --cover-level-m 52.4 "
            "--invert-level-m 49.2",
            "manhole add MH2 --catchment NE --depth-m 3.4 --cover-level-m 51.8 "
            "--invert-level-m 48.4",
            "manhole add MH3 --catchment NE --depth-m 3.45 --cover-level-m 51.8 "
            "--invert-level-m 48.35",
            "pipe add P1 --upstream MH1 --downstream MH2 --diameter-mm 300 "
            "--length-m 100 --material clay",
            "pipe add P2 --upstream MH2 --downstream MH3 --diameter-mm 200 "
            "--length-m 50 --material pvc",
            "flushing route-add R1 'High Street' --catchment NE --interval-days 90 "
            "--target-velocity-m-s 0.9 --crew-size 2 --criticality high",
            "flushing routes --catchment NE",
            "flushing route-show R1",
            "flushing segment-add S1 --route R1 --pipe P1 --sequence-no 1",
            "flushing segment-add S2 --route R1 --pipe P2 --sequence-no 2",
            "flushing segments --route R1",
            "flushing sediment-add O1 --pipe P1 --on-date 2026-02-01 --depth-mm 90 "
            "--grade 4 --method cctv",
            "flushing sediment-add O2 --pipe P2 --on-date 2026-02-01 --depth-mm 50 "
            "--grade 5 --method sonar",
            "flushing sediment --pipe P1",
            "flushing risk R1 --as-of 2026-03-01",
            "flushing schedule --catchment NE --as-of 2026-03-01",
            "flushing due --within-days 30 --as-of 2026-03-01",
            "flushing budget --horizon-days 30 --water-cost-cents-per-m3 100 "
            "--crew-cost-cents-per-hour 5000 --as-of 2026-03-01",
            "flushing event-add E1 --route R1 --on-date 2026-03-01 --water-m3 25 "
            "--duration-min 60 --velocity-m-s 1.0 --sediment-removed-kg 120 "
            "--sediment-before-mm 80 --sediment-after-mm 20 --crew-hours 4 "
            "--cost-cents 6000",
            "flushing events --route R1",
            "flushing effectiveness R1 --since 2026-03-01 --until 2026-03-31",
            "flushing summary --catchment NE --as-of 2026-03-02",
            "flushing trend --catchment NE",
            "flushing compare --since 2026-03-01 --until 2026-03-31",
            "flushing route-status R1 suspended",
            "flushing route-status R1 active",
        ),
        (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    )
    assert as_dict(payloads[15])["risk_score"] == 63.9
    assert as_dict(payloads[18])["total_cost_cents"] == 15592
    assert as_dict(payloads[19])["sediment_removal_pct"] == 75.0
    code, payload = cli("flushing", "route-show", "NOPE")
    assert code == 2 and as_dict(payload)["error"] == "not_found"


def test_fuel_cli(
    cli: CliRunner, db: str, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    payloads = run_table(
        cli,
        (
            "asset add GEN1 --plant NORTH 'Standby set' --kind generator",
            "fuel tank-add T1 'Main diesel' --plant NORTH --kind diesel "
            "--capacity-litres 10000 --reserve-litres 1000 --reorder-litres 2500 "
            "--burn-litres-per-hour 40 --rated-load-kw 500 --asset GEN1 "
            "--unit-cost-cents-per-litre 150",
            "fuel tanks --plant NORTH",
            "fuel tank-show T1",
            "fuel reading-add R1 --tank T1 --on-date 2026-03-01 --level-litres 2000",
            "fuel readings --tank T1",
            "fuel delivery-add D1 --tank T1 --on-date 2026-03-02 --invoiced-litres 3000 "
            "--dipped-before-litres 2000 --dipped-after-litres 4900 "
            "--unit-cost-cents-per-litre 150",
            "fuel deliveries --tank T1",
            "fuel consumption-add C1 --tank T1 --on-date 2026-03-03 --litres 120 "
            "--run-hours 2 --load-pct 100",
            "fuel consumption --tank T1",
            "fuel quality-add Q1 --tank T1 --on-date 2026-03-03 --water-ppm 300 "
            "--sediment-mg-l 30 --polished-litres 500",
            "fuel quality --tank T1",
            "fuel autonomy T1 --as-of 2026-03-01",
            "fuel reorder --plant NORTH --as-of 2026-03-01",
            "fuel reconciliation --plant NORTH",
            "fuel summary --plant NORTH --as-of 2026-03-01",
            "fuel watchlist --plant NORTH --as-of 2026-03-01",
            "fuel trend --plant NORTH",
            "fuel tank-status T1 maintenance",
        ),
        (0, 0, 0, 0, 1, 0, 1, 0, 1, 0, 1, 0, 1, 1, 1, 1, 1, 0, 0),
    )
    assert as_dict(payloads[12])["autonomy_hours"] == 30.77
    assert as_dict(payloads[14])["variance_pct"] == -3.33
    code, payload = cli("fuel", "tank-show", "NOPE")
    assert code == 2 and as_dict(payload)["error"] == "not_found"
    target = tmp_path / "fuel.csv"
    code, payload = cli("export-csv", "fuel_deliveries", str(target), "--plant", "NORTH")
    assert code == 0 and as_dict(payload)["rows"] == 1
    assert "NORTH,T1,D1,2026-03-02,3000.0" in target.read_text(encoding="utf-8")
    assert main(["--db", db, "--actor", ACTOR, "fuel", "tanks"]) == 0
    assert "T1" in capsys.readouterr().out
