"""Sludge-route and wet-weather CLI: exit codes 0, 1 and 2."""

from __future__ import annotations

from tests.conftest import CliRunner


def seed_route_cli(cli_ok: CliRunner) -> None:
    cli_ok(
        "sludge-route",
        "outlet-add",
        "LAND",
        "--plant",
        "NORTH",
        "Land site",
        "land_application",
        "--distance-km",
        "10",
        "--weekly-capacity-wet-tonnes",
        "30",
        "--gate-fee",
        "40.00",
        "--haul-rate",
        "0.50",
        "--min-dry-solids-pct",
        "15",
        "--max-dry-solids-pct",
        "40",
    )
    cli_ok(
        "sludge-route",
        "outlet-add",
        "COMP",
        "--plant",
        "NORTH",
        "Compost site",
        "composting",
        "--distance-km",
        "40",
        "--weekly-capacity-wet-tonnes",
        "100",
        "--gate-fee",
        "30.00",
        "--haul-rate",
        "0.50",
        "--min-dry-solids-pct",
        "15",
        "--max-dry-solids-pct",
        "40",
    )
    cli_ok(
        "sludge",
        "add",
        "B1",
        "--plant",
        "NORTH",
        "--produced-on",
        "2026-03-02",
        "--wet-tonnes",
        "40",
        "--dry-solids-pct",
        "25",
    )
    cli_ok("sludge", "transition", "B1", "dewatered")


def test_sludge_route_cli_happy_path(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_route_cli(cli_ok)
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
        cli_ok(
            "sludge-route",
            "actual",
            row["code"],
            "--actual-wet-tonnes",
            str(row["wet_tonnes"]),
            "--actual-cost",
            f"{row['cost_cents'] / 100:.2f}",
            "--delivered-on",
            "2026-03-10",
        )
    done = cli_ok("sludge-route", "variance", "WK10")
    assert done["cost_variance_cents"] == 0
    schedule = cli_ok("sludge-route", "schedule", "--plant", "NORTH", "--week-start", "2026-03-09")
    assert schedule["planned_wet_tonnes"] == 40.0
    utilisation = cli_ok(
        "sludge-route", "utilisation", "--plant", "NORTH", "--week-start", "2026-03-09"
    )
    assert utilisation["allocated_wet_tonnes"] == 40.0


def test_sludge_route_cli_negative_and_invalid(cli_ok: CliRunner, cli: CliRunner) -> None:
    seed_route_cli(cli_ok)
    cli_ok(
        "sludge",
        "add",
        "SOUP",
        "--plant",
        "NORTH",
        "--produced-on",
        "2026-03-02",
        "--wet-tonnes",
        "10",
        "--dry-solids-pct",
        "5",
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
    code, error = cli(
        "sludge-route", "plan-add", "BAD", "--plant", "NORTH", "--week-start", "2026-03-10"
    )
    assert code == 2
    assert error["error"] == "invalid_input"
    code, error = cli(
        "sludge-route",
        "outlet-add",
        "X1",
        "--plant",
        "NORTH",
        "x",
        "landfill",
        "--distance-km",
        "1",
        "--weekly-capacity-wet-tonnes",
        "10",
        "--gate-fee",
        "1.005",
        "--haul-rate",
        "0.50",
        "--min-dry-solids-pct",
        "15",
        "--max-dry-solids-pct",
        "40",
    )
    assert code == 2
    assert error["error"] == "invalid_input"
    suspended = cli_ok("sludge-route", "outlet-status", "COMP", "suspended")
    assert suspended["status"] == "suspended"
    code, cancelled = cli("sludge-route", "plan-cancel", "WK10")
    assert code == 0
    assert cancelled["status"] == "cancelled"
