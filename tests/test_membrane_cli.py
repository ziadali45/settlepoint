"""Membrane CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_membrane_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok(
        "membrane",
        "add",
        "MBR1",
        "--plant",
        "NORTH",
        "Train 1",
        "--membrane-area-m2",
        "10000",
        "--design-flux-lmh",
        "20",
        "--max-tmp-kpa",
        "50",
    )
    day = cli_ok(
        "membrane",
        "record",
        "MBR1",
        "--on-date",
        "2026-03-01",
        "--permeate-m3",
        "4800",
        "--feed-m3",
        "5400",
        "--tmp-kpa",
        "40",
    )
    assert day["permeability_lmh_per_kpa"] == 0.5
    assert cli_ok("membrane", "show", "MBR1")["latest_permeability"] == 0.5
    assert cli_ok("membrane", "list", "--plant", "NORTH")
    assert cli_ok("membrane", "readings", "MBR1")
    cli_ok(
        "membrane",
        "clean",
        "CL1",
        "MBR1",
        "--cleaned-on",
        "2026-03-05",
        "recovery",
        "--permeability-before",
        "0.4",
        "--permeability-after",
        "0.52",
    )
    assert cli_ok("membrane", "cleans", "--train", "MBR1")
    code, summary = cli("membrane", "summary", "MBR1")
    assert code == 0
    assert summary["days"] == 1
    code, fouling = cli("membrane", "fouling", "MBR1", "--clean-threshold", "0.3")
    assert code == 1
    assert fouling["partial"] is True
    code, compared = cli("membrane", "compare", "--plant", "NORTH")
    assert code == 0
    assert compared["best_permeability"] == "MBR1"
    capacity = cli_ok("membrane", "capacity", "--plant", "NORTH", "--required-m3d", "4000")
    assert capacity["covers_requirement"] is True
    assert cli_ok("membrane", "status", "MBR1", "standby")["status"] == "standby"
