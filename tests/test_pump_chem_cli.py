"""CLI end-to-end for pump-opt and chem-supply, transfer and CSV."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import pytest

from settlepoint.cli import main
from tests.conftest import ACTOR

Cli = Callable[..., tuple[int, Any]]
TODAY = datetime.now(timezone.utc).date().isoformat()


def seed_pump_cli(cli_ok: Callable[..., Any]) -> None:
    cli_ok(
        "pump-opt",
        "station-add",
        "PS1",
        "--plant",
        "NORTH",
        "--name",
        "Inlet",
        "--min-flow-m3h",
        "50",
        "--max-flow-m3h",
        "1000",
        "--wet-well-min-m",
        "0.5",
        "--wet-well-max-m",
        "3",
        "--max-starts-per-hour",
        "4",
        "--static-head-m",
        "5",
    )
    for suffix, role, efficiency in (("1", "duty", "80"), ("2", "assist", "50")):
        cli_ok(
            "asset", "add", f"PUMP{suffix}", "--plant", "NORTH", f"Pump {suffix}", "--kind", "pump"
        )
        cli_ok(
            "pump-opt",
            "duty-add",
            f"D{suffix}",
            "--station",
            "PS1",
            "--asset",
            f"PUMP{suffix}",
            "--role",
            role,
            "--rated-flow-m3h",
            "400",
            "--rated-head-m",
            "20",
            "--rated-power-kw",
            "40",
        )
        for flow in ("200", "400"):
            cli_ok(
                "pump-opt",
                "curve-add",
                "--duty",
                f"D{suffix}",
                "--flow-m3h",
                flow,
                "--head-m",
                "20",
                "--efficiency-pct",
                efficiency,
            )
    cli_ok(
        "pump-opt",
        "tariff-add",
        "NIGHT",
        "--station",
        "PS1",
        "--name",
        "Night",
        "--start-hour",
        "22",
        "--end-hour",
        "6",
        "--price-per-kwh",
        "0.10",
    )


def test_pump_opt_cli_json_and_text(
    cli: Cli, cli_ok: Callable[..., Any], db: str, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_pump_cli(cli_ok)
    code, payload = cli(
        "pump-opt",
        "optimise",
        "RUN1",
        "--station",
        "PS1",
        "--run-on",
        "2026-03-01",
        "--target-flow-m3h",
        "360",
        "--target-head-m",
        "10",
        "--hours",
        "2",
        "--wet-well-level-m",
        "1.5",
        "--hour",
        "23",
    )
    assert code == 0
    assert payload["recommended_duty_codes"] == ["D1"]
    assert payload["savings_cents"] == 147
    code, payload = cli("pump-opt", "runs", "--station", "PS1")
    assert code == 0
    assert payload[0]["code"] == "RUN1"
    code, payload = cli(
        "pump-opt", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert code == 0
    assert payload["savings"] == "1.47"
    code, payload = cli(
        "pump-opt",
        "optimise",
        "RUN2",
        "--station",
        "PS1",
        "--run-on",
        "2026-03-01",
        "--target-flow-m3h",
        "10",
        "--target-head-m",
        "10",
        "--hours",
        "1",
        "--wet-well-level-m",
        "1.5",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    assert main(["--db", db, "--actor", ACTOR, "pump-opt", "station-list"]) == 0
    assert "PS1" in capsys.readouterr().out


def test_chem_supply_cli_exit_codes(cli: Cli, cli_ok: Callable[..., Any]) -> None:
    cli_ok("chemical", "add", "FERRIC", "Ferric chloride", "--unit", "kg")
    cli_ok("chem-supply", "supplier-add", "SUP1", "--name", "Primary", "--lead-time-days", "4")
    cli_ok(
        "chem-supply",
        "contract-add",
        "CON1",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--supplier",
        "SUP1",
        "--role",
        "primary",
        "--unit-price",
        "1.50",
        "--starts-on",
        "2026-01-01",
        "--min-order-qty",
        "200",
    )
    cli_ok("stock", "receive", "--plant", "NORTH", "--chemical", "FERRIC", "150")
    cli_ok("stock", "dose", "--plant", "NORTH", "--chemical", "FERRIC", "100")
    code, payload = cli(
        "chem-supply",
        "cover",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--as-of",
        TODAY,
        "--window-days",
        "10",
    )
    assert code == 0
    assert payload["cover_days"] == 5.0
    code, payload = cli(
        "chem-supply",
        "reorder",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--as-of",
        TODAY,
        "--window-days",
        "10",
    )
    assert code == 1
    assert payload["needs_order"] is True
    assert payload["recommended_order_qty"] == 200.0
    code, payload = cli(
        "chem-supply", "dual-check", "--plant", "NORTH", "--chemical", "FERRIC", "--as-of", TODAY
    )
    assert code == 1
    assert payload["dual_sourced"] is False
    code, payload = cli(
        "chem-supply",
        "delivery-add",
        "DLV1",
        "--contract",
        "CON1",
        "--ordered-on",
        "2026-03-01",
        "--promised-on",
        "2026-03-05",
        "--quantity",
        "100",
        "--delivered-on",
        "2026-03-07",
        "--accepted-qty",
        "80",
    )
    assert code == 1
    assert payload["status"] == "partial"
    code, payload = cli(
        "chem-supply",
        "contract-add",
        "BAD",
        "--plant",
        "NORTH",
        "--chemical",
        "FERRIC",
        "--supplier",
        "SUP1",
        "--role",
        "alternate",
        "--unit-price",
        "1.234",
        "--starts-on",
        "2026-01-01",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"
    code, payload = cli(
        "chem-supply",
        "summary",
        "--plant",
        "SOUTH",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-31",
    )
    assert code == 2
    assert payload["error"] == "not_found"
