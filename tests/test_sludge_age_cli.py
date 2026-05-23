"""Sludge-age CLI surface."""

from __future__ import annotations

from tests.conftest import CliRunner, assert_daily_plan_cli


def test_sludge_age_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    assert_daily_plan_cli(
        cli,
        cli_ok,
        "sludge-age",
        "--plant NORTH --on-date 2026-03-01 --basin-volume-m3 10000 --mlss-mg-l 3000"
        " --waste-flow-m3d 200 --effluent-flow-m3d 20000 --mlvss-mg-l 2100"
        " --waste-solids-mg-l 8000 --effluent-tss-mg-l 15 --influent-bod-kg 4200",
        day_key="srt_days",
        day_value=15.79,
        plan="wasting-plan --plant NORTH --target-srt-days 14",
        plan_key="waste_flow_m3d",
        best_key="highest_srt",
    )
