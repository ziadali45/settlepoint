"""Sludge-age CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner


def test_sludge_age_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    day = cli_ok(
        "sludge-age",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--basin-volume-m3",
        "10000",
        "--mlss-mg-l",
        "3000",
        "--waste-flow-m3d",
        "200",
        "--effluent-flow-m3d",
        "20000",
        "--mlvss-mg-l",
        "2100",
        "--waste-solids-mg-l",
        "8000",
        "--effluent-tss-mg-l",
        "15",
        "--influent-bod-kg",
        "4200",
    )
    assert day["srt_days"] == 15.79
    assert cli_ok("sludge-age", "readings", "--plant", "NORTH")
    code, summary = cli("sludge-age", "summary", "--plant", "NORTH")
    assert code == 0
    assert summary["days"] == 1
    assert cli_ok("sludge-age", "trend", "--plant", "NORTH")["months"]
    plan = cli_ok("sludge-age", "wasting-plan", "--plant", "NORTH", "--target-srt-days", "14")
    assert plan["waste_flow_m3d"] > 0
    code, compared = cli("sludge-age", "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert code == 0
    assert compared["highest_srt"] == "NORTH"
