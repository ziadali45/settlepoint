"""Dispatch CLI surface: units, plan, actual, variance, exit codes."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_dispatch_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    unit = cli_ok(
        "dispatch",
        "unit-add",
        "CHP1",
        "Engine 1",
        "--plant",
        "NORTH",
        "--capacity-kw",
        "100",
        "--min-load-pct",
        "50",
        "--min-run-hours",
        "2",
        "--start-cost",
        "5.00",
        "--heat-ratio",
        "1",
    )
    assert unit["start_cost_cents"] == 500
    assert unit["dispatchable"] is False
    curved = cli_ok("dispatch", "unit-curve", "CHP1", "--points", "50:30,100:40")
    assert curved["full_load_efficiency_pct"] == 40.0
    assert cli_ok("dispatch", "unit-list", "--plant", "NORTH")[0]["code"] == "CHP1"
    assert cli_ok("dispatch", "unit-show", "CHP1")["min_load_kw"] == 50.0
    code, plan = cli(
        "dispatch",
        "plan",
        "PLAN1",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--gas-m3",
        "167.17",
        "--methane-pct",
        "60",
        "--heat-demand-kwh",
        "2400",
        "--site-demand-kwh",
        "2400",
        "--import-price",
        "0.20",
        "--export-price",
        "0.05",
        "--heat-value",
        "0.03",
    )
    assert code == 1
    assert plan["generation_kwh"] == 400.0
    assert plan["net_cents"] == -39300
    assert plan["problems"] == ["unmet_heat"]
    code, shown = cli("dispatch", "plan-show", "PLAN1")
    assert code == 1
    assert len(shown["slots"]) == 4
    assert cli_ok("dispatch", "plan-list", "--plant", "NORTH")[0]["code"] == "PLAN1"
    code, missing = cli("dispatch", "variance", "PLAN1")
    assert code == 1
    assert missing["partial"] is True
    scored = cli_ok(
        "dispatch",
        "actual",
        "PLAN1",
        "--gas-m3",
        "167.168",
        "--electricity-kwh",
        "360",
        "--heat-kwh",
        "360",
        "--import-kwh",
        "2040",
        "--export-kwh",
        "0",
        "--starts",
        "1",
        "--start-cost",
        "5.00",
    )
    assert scored["within_tolerance"] is True
    assert scored["net_variance_cents"] == -920
    assert cli_ok("dispatch", "variance", "PLAN1")["actual_net_cents"] == -40220
    summary = cli_ok(
        "dispatch", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert summary["actual_coverage_pct"] == 100.0
    compared = cli_ok("dispatch", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared["best_net_value"] == "NORTH"
    assert cli_ok("dispatch", "unit-status", "CHP1", "standby")["status"] == "standby"


def test_dispatch_cli_refusals_exit_2(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok("dispatch", "unit-add", "CHP1", "Engine 1", "--plant", "NORTH", "--capacity-kw", "100")
    code, payload = cli("dispatch", "unit-curve", "CHP1", "--points", "50-30,100:40")
    assert code == 2
    assert payload["error"] == "invalid_input"
    code, _payload = cli("dispatch", "unit-status", "CHP1", "in_service")
    assert code == 2
    cli_ok("dispatch", "unit-curve", "CHP1", "--points", "50:30,100:40")
    code, payload = cli(
        "dispatch",
        "plan",
        "PLAN1",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-02",
        "--gas-m3",
        "100",
        "--methane-pct",
        "60",
        "--heat-demand-kwh",
        "100",
        "--site-demand-kwh",
        "100",
        "--import-price",
        "0.1234567",
        "--export-price",
        "0.05",
        "--heat-value",
        "0.03",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    code, payload = cli("dispatch", "plan-show", "NOPE")
    assert code == 2
    assert payload["error"] == "not_found"
