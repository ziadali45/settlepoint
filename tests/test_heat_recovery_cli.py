"""Heat recovery CLI surface: registry, balance, outlook, exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


def seed_cli(cli_ok: CliRunner) -> None:
    for args in (
        (
            "heat",
            "source-add",
            "JACKET1",
            "Jacket circuit",
            "--plant",
            "NORTH",
            "--kind",
            "jacket",
            "--capacity-kw",
            "200",
            "--recovery-efficiency-pct",
            "80",
        ),
        (
            "heat",
            "source-add",
            "EXH1",
            "Exhaust exchanger",
            "--plant",
            "NORTH",
            "--kind",
            "exhaust",
            "--capacity-kw",
            "100",
            "--recovery-efficiency-pct",
            "50",
        ),
        (
            "heat",
            "sink-add",
            "SLUDGE1",
            "Sludge feed heating",
            "--plant",
            "NORTH",
            "--kind",
            "sludge_feed",
            "--demand-kw",
            "120",
            "--priority",
            "1",
        ),
        (
            "heat",
            "sink-add",
            "BLDG1",
            "Building heat",
            "--plant",
            "NORTH",
            "--kind",
            "building",
            "--demand-kw",
            "80",
            "--priority",
            "2",
        ),
    ):
        cli_ok(*args)


def test_heat_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_cli(cli_ok)
    sources = cli_ok("heat", "source-list", "--plant", "NORTH")
    assert {s["code"]: s["recoverable_kw"] for s in sources} == {"EXH1": 50.0, "JACKET1": 160.0}
    assert cli_ok("heat", "sink-list", "--plant", "NORTH")[0]["code"] == "SLUDGE1"
    capacity = cli_ok("heat", "capacity", "--plant", "NORTH")
    assert capacity["coverage_pct"] == 105.0
    balanced = cli_ok(
        "heat",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--ambient-temp-c",
        "5",
        "--jacket-kwh",
        "2000",
        "--exhaust-kwh",
        "1000",
        "--sludge-demand-kwh",
        "2200",
        "--building-demand-kwh",
        "800",
    )
    assert balanced["balanced"] is True
    code, cold = cli(
        "heat",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--ambient-temp-c",
        "0",
        "--jacket-kwh",
        "1500",
        "--exhaust-kwh",
        "500",
        "--sludge-demand-kwh",
        "2400",
        "--building-demand-kwh",
        "1000",
        "--boiler-heat-kwh",
        "1000",
    )
    assert code == 1
    assert cold["unmet_kwh"] == 400.0
    code, mild = cli(
        "heat",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-03",
        "--ambient-temp-c",
        "10",
        "--jacket-kwh",
        "3000",
        "--exhaust-kwh",
        "1000",
        "--sludge-demand-kwh",
        "1500",
        "--building-demand-kwh",
        "500",
    )
    assert code == 1
    assert mild["problems"] == ["surplus_dumped"]
    assert len(cli_ok("heat", "days", "--plant", "NORTH")) == 3
    summary = cli_ok("heat", "summary", "--plant", "NORTH")
    assert summary["effectiveness_pct"] == 83.3
    assert cli_ok("heat", "trend", "--plant", "NORTH")["months"][0]["days"] == 3
    compared = cli_ok("heat", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["best_effectiveness"] == "NORTH"
    code, outlook = cli("heat", "cold-snap", "--plant", "NORTH", "--forecast-temp-c", "0")
    assert code == 1
    assert outlook["boiler_needed_kwh"] == 1500.0
    assert cli_ok("heat", "source-status", "EXH1", "standby")["status"] == "standby"
    assert cli_ok("heat", "sink-status", "BLDG1", "isolated")["status"] == "isolated"


def test_heat_cli_refusals_exit_2(cli_ok: CliRunner, cli: CliRunner) -> None:
    code, payload = cli(
        "heat",
        "source-add",
        "SRC1",
        "Too good",
        "--plant",
        "NORTH",
        "--kind",
        "jacket",
        "--capacity-kw",
        "100",
        "--recovery-efficiency-pct",
        "101",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    seed_cli(cli_ok)
    code, _payload = cli(
        "heat",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--ambient-temp-c",
        "5",
        "--jacket-kwh",
        "6000",
        "--sludge-demand-kwh",
        "6000",
    )
    assert code == 2
    cli_ok("heat", "sink-status", "BLDG1", "removed")
    code, payload = cli("heat", "sink-status", "BLDG1", "active")
    assert code == 2
    assert payload["error"] == "invalid_transition"
    code, summary = cli("heat", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["partial"] is True
