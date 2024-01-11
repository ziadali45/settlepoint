"""FOG CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_fog_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    cli_ok("fog", "trap-add", "GT1", "--plant", "NORTH", "Cafe", "--trap-capacity-litres", "1000")
    code, inspection = cli(
        "fog", "inspect", "I1", "GT1", "--inspected-on", "2026-03-01", "--grease-depth-pct", "30"
    )
    assert code == 1
    assert inspection["result"] == "advisory"
    assert cli_ok("fog", "trap-show", "GT1")["latest_grease_depth_pct"] == 30.0
    assert cli_ok("fog", "traps", "--plant", "NORTH")
    assert cli_ok("fog", "inspections", "--trap", "GT1")
    serviced = cli_ok(
        "fog",
        "service",
        "S1",
        "GT1",
        "--serviced-on",
        "2026-03-03",
        "--volume-removed-litres",
        "300",
        "--cost",
        "150",
    )
    assert serviced["cost"] == "150.00"
    assert cli_ok("fog", "services", "--trap", "GT1")
    code, due = cli("fog", "due", "--plant", "NORTH", "--as-of", "2026-03-10")
    assert code == 0
    assert due["due"] == []
    code, rate = cli("fog", "fill-rate", "GT1")
    assert code == 1
    assert rate["partial"] is True
    summary = cli_ok("fog", "summary", "--plant", "NORTH")
    assert summary["traps"] == 1
    assert cli_ok("fog", "trap-status", "GT1", "removed")["status"] == "removed"
