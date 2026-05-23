"""Sludge-route and wet-weather CLI: exit codes 0, 1 and 2."""

from __future__ import annotations

from tests.conftest import CliRunner, seed_sludge_route_cli
from tests.conftest import cli_command as _run
from tests.conftest import cli_ok_command as _ok


def test_sludge_route_cli_happy_path(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_sludge_route_cli(cli_ok)
    outlets = cli_ok("sludge-route", "outlets", "--plant", "NORTH")
    assert [row["code"] for row in outlets] == ["COMP", "LAND"]
    shown = cli_ok("sludge-route", "outlet-show", "LAND")
    assert shown["gate_fee_cents_per_wet_tonne"] == 4000
    assert shown["haul_cents_per_tonne_km"] == 50
    quote = cli_ok("sludge-route", "quote", "B1", "LAND")
    assert quote["cost_cents"] == 180000
    alternatives = cli_ok("sludge-route", "alternatives", "B1")
    assert alternatives["cheapest_outlet"] == "LAND"
    cli_ok("sludge-route", "plan-add", "WK10", "--plant", "NORTH", "--week-start", "2026-03-09")
    built = cli_ok("sludge-route", "plan-build", "WK10", "--batch", "B1")
    assert built["planned_cost_cents"] == 185000
    assert built["allocations"] == 2
    plans = cli_ok("sludge-route", "plans", "--plant", "NORTH")
    assert plans[0]["code"] == "WK10"
    plan = cli_ok("sludge-route", "plan-show", "WK10")
    assert plan["planned_wet_tonnes"] == 40.0
    cli_ok("sludge-route", "plan-confirm", "WK10")
    code, variance = cli("sludge-route", "variance", "WK10")
    assert code == 1
    assert variance["outstanding"] == 2
    for row in plan["allocation_rows"]:
        _ok(
            cli_ok,
            f"sludge-route actual {row['code']} --actual-wet-tonnes {row['wet_tonnes']}"
            f" --actual-cost {row['cost_cents'] / 100:.2f} --delivered-on 2026-03-10",
        )
    done = cli_ok("sludge-route", "variance", "WK10")
    assert done["cost_variance_cents"] == 0
    schedule = cli_ok("sludge-route", "schedule", "--plant", "NORTH", "--week-start", "2026-03-09")
    assert schedule["planned_wet_tonnes"] == 40.0
    utilisation = _ok(cli_ok, "sludge-route utilisation --plant NORTH --week-start 2026-03-09")
    assert utilisation["allocated_wet_tonnes"] == 40.0


def test_sludge_route_cli_negative_and_invalid(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_sludge_route_cli(cli_ok)
    _ok(
        cli_ok,
        "sludge add SOUP --plant NORTH --produced-on 2026-03-02 --wet-tonnes 10 --dry-solids-pct 5",
    )
    cli_ok("sludge", "transition", "SOUP", "dewatered")
    code, quote = cli("sludge-route", "quote", "SOUP", "LAND")
    assert code == 1
    assert quote["reasons"] == ["cake_too_wet"]
    code, alternatives = cli("sludge-route", "alternatives", "SOUP")
    assert code == 1
    assert alternatives["cheapest_outlet"] is None
    cli_ok("sludge-route", "plan-add", "WK10", "--plant", "NORTH", "--week-start", "2026-03-09")
    code, built = cli("sludge-route", "plan-build", "WK10")
    assert code == 1
    assert built["unassigned"][0]["batch_code"] == "SOUP"
    code, error = _run(cli, "sludge-route plan-add BAD --plant NORTH --week-start 2026-03-10")
    assert code == 2
    assert error["error"] == "invalid_input"
    code, error = _run(
        cli,
        "sludge-route outlet-add X1 --plant NORTH x landfill --distance-km 1"
        " --weekly-capacity-wet-tonnes 10 --gate-fee 1.005 --haul-rate 0.50"
        " --min-dry-solids-pct 15 --max-dry-solids-pct 40",
    )
    assert code == 2
    assert error["error"] == "invalid_input"
    suspended = cli_ok("sludge-route", "outlet-status", "COMP", "suspended")
    assert suspended["status"] == "suspended"
    code, cancelled = cli("sludge-route", "plan-cancel", "WK10")
    assert code == 0
    assert cancelled["status"] == "cancelled"


def test_wet_weather_cli_flow(cli_ok: CliRunner, cli: CliRunner) -> None:
    _ok(
        cli_ok,
        "wet-weather profile-set WW-NORTH --plant NORTH --pass-forward-m3h 1000"
        " --dry-weather-flow-m3h 400 --runoff-coefficient 0.5 --catchment-area-ha 100",
    )
    profiles = cli_ok("wet-weather", "profiles")
    assert profiles[0]["code"] == "WW-NORTH"
    shown = cli_ok("wet-weather", "profile-show", "WW-NORTH")
    assert shown["runoff_coefficient"] == 0.5
    code, assessed = _run(
        cli, "wet-weather assess --plant NORTH --rainfall-mm 20 --duration-hours 10"
    )
    assert code == 1
    assert assessed["predicted_peak_m3h"] == 2400.0
    assert assessed["recommendation"] == "urgent_drawdown"
    code, calm = _run(cli, "wet-weather assess --plant NORTH --rainfall-mm 2 --duration-hours 10")
    assert code == 1  # no storm tanks recorded, so storage is unmeasured
    assert calm["recommendation"] == "none"
    assert calm["partial"] is True
    code, forecast = _run(
        cli,
        "wet-weather forecast-add F1 --plant NORTH --issued-at 2026-03-09T06:00:00Z"
        " --starts-at 2026-03-09T18:00:00Z --duration-hours 10 --rainfall-mm 20",
    )
    assert code == 1
    assert forecast["status"] == "issued"
    forecasts = cli_ok("wet-weather", "forecasts", "--plant", "NORTH")
    assert forecasts[0]["code"] == "F1"
    assert cli_ok("wet-weather", "forecast-show", "F1")["lead_hours"] == 12.0
    code, watchlist = cli("wet-weather", "watchlist")
    assert code == 1
    assert watchlist["at_risk"] == 1
    code, drawdown = cli("wet-weather", "drawdown", "--plant", "NORTH")
    assert code == 1
    assert drawdown["drawdown_needed_m3"] == 4900.0
    assert drawdown["shortfall_m3"] == 4900.0
    verified = _ok(
        cli_ok,
        "wet-weather actual F1 --actual-peak-m3h 2160 --actual-rainfall-mm 18"
        " --observed-at 2026-03-10T06:00:00Z",
    )
    assert verified["peak_error_pct"] == -10.0
    code, accuracy = cli("wet-weather", "accuracy", "--plant", "NORTH")
    assert code == 1
    assert accuracy["verified"] == 1
    assert accuracy["partial"] is True
    code, trend = cli("wet-weather", "trend", "--plant", "NORTH")
    assert code == 0
    assert trend["months"][0]["month"] == "2026-03"
    code, summary = cli("wet-weather", "summary", "--plant", "NORTH")
    assert code == 1
    assert summary["forecasts_by_status"] == {"verified": 1}
    code, error = _run(cli, "wet-weather assess --plant NORTH --rainfall-mm -1 --duration-hours 10")
    assert code == 2
    assert error["error"] == "invalid_input"
