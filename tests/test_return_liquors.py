"""Return liquor load share, balancing and CLI."""

from __future__ import annotations

import pytest

from settlepoint import plants, return_liquors
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    return_liquors.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        centrate_flow_m3d=200.0,
        centrate_ammonia_mg_l=800.0,
        supernatant_flow_m3d=100.0,
        supernatant_ammonia_mg_l=400.0,
        influent_flow_m3d=20000.0,
        influent_ammonia_mg_l=40.0,
        balance_tank_level_pct=50.0,
    )
    return store


def test_load_share_maths(seeded: Store) -> None:
    day = return_liquors.list_readings(seeded, "NORTH")[0]
    assert day["centrate_ammonia_kg"] == pytest.approx(160.0)
    assert day["supernatant_ammonia_kg"] == pytest.approx(40.0)
    assert day["return_ammonia_kg"] == pytest.approx(200.0)
    assert day["influent_ammonia_kg"] == pytest.approx(800.0)
    assert day["return_share_pct"] == pytest.approx(25.0)
    assert day["performing"] is True


def test_high_share_and_summary(seeded: Store) -> None:
    bad = return_liquors.record_reading(
        seeded,
        ACTOR,
        "NORTH",
        "2026-03-02",
        centrate_flow_m3d=400.0,
        centrate_ammonia_mg_l=1000.0,
        influent_flow_m3d=20000.0,
        influent_ammonia_mg_l=40.0,
        balance_tank_level_pct=95.0,
    )
    assert bad["return_share_pct"] == pytest.approx(50.0)
    assert "return_ammonia_share_high" in bad["problems"]
    assert "balance_tank_near_full" in bad["problems"]
    summary = return_liquors.return_liquor_summary(seeded, "NORTH")
    assert summary["high_share_days"] == ["2026-03-02"]
    assert summary["balance_full_days"] == ["2026-03-02"]
    assert return_liquors.return_liquor_trend(seeded, "NORTH")["months"]


def test_balancing_plan_and_compare(seeded: Store) -> None:
    plan = return_liquors.balancing_plan(seeded, "NORTH", 600.0, 24.0)
    assert plan["stored_m3"] == pytest.approx(300.0)
    assert plan["total_to_return_m3"] == pytest.approx(600.0)
    assert plan["metering_rate_m3h"] == pytest.approx(25.0)
    assert plan["fits_tank"] is True
    plants.create_plant(seeded, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = return_liquors.compare_plants(seeded, "2026-03-01", "2026-03-31")
    assert compared["lowest_return_share"] == "NORTH"
    assert compared["partial"] is True


def test_return_liquors_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    day = cli_ok(
        "return-liquors",
        "record",
        "--plant",
        "NORTH",
        "--on-date",
        "2026-03-01",
        "--centrate-flow-m3d",
        "200",
        "--centrate-ammonia-mg-l",
        "800",
        "--influent-flow-m3d",
        "20000",
        "--influent-ammonia-mg-l",
        "40",
        "--balance-tank-level-pct",
        "50",
    )
    assert day["return_share_pct"] == 20.0
    assert cli_ok("return-liquors", "readings", "--plant", "NORTH")
    code, summary = cli("return-liquors", "summary", "--plant", "NORTH")
    assert code == 0
    assert summary["days"] == 1
    assert cli_ok("return-liquors", "trend", "--plant", "NORTH")["months"]
    plan = cli_ok(
        "return-liquors", "balancing-plan", "--plant", "NORTH", "--balance-tank-volume-m3", "600"
    )
    assert plan["metering_rate_m3h"] > 0
    code, compared = cli(
        "return-liquors", "compare", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert code == 0
    assert compared["lowest_return_share"] == "NORTH"
