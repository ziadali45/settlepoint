"""Blower registry, DO observations, setpoint, staging and summaries."""

from __future__ import annotations

import pytest

from settlepoint import blower_opt, blower_reports, blower_summary, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def blowers(store: Store, plant: dict[str, object]) -> Store:
    create = blower_opt.create_blower
    create(store, ACTOR, "B1", "NORTH", "Blower 1", 4000.0, 200.0, basin="Lane 1")
    create(
        store,
        ACTOR,
        "B2",
        "NORTH",
        "Blower 2",
        3000.0,
        120.0,
        min_turndown_pct=30.0,
        design_ote_pct=30.0,
    )
    create(store, ACTOR, "B3", "NORTH", "Blower 3", 2000.0, 90.0, min_turndown_pct=50.0)
    return store


def observe(
    store: Store,
    code: str,
    on_date: str,
    airflow: float,
    power: float,
    dissolved: float,
    bod: float,
    nitrogen: float,
    blower: str = "B1",
) -> dict[str, object]:
    return blower_opt.record_observation(
        store,
        ACTOR,
        code,
        blower,
        on_date,
        airflow,
        power,
        dissolved,
        bod,
        nitrogen,
        temperature_c=15.0,
        flow_m3d=20000.0,
        tariff_millicents_per_kwh=12500,
    )


def test_registry_and_status_transitions(blowers: Store) -> None:
    listed = blower_opt.list_blowers(blowers, "NORTH", "in_service")
    assert [row["code"] for row in listed] == ["B1", "B2", "B3"]
    assert blower_opt.get_blower(blowers, "B1")["basin"] == "Lane 1"
    assert blower_opt.set_blower_status(blowers, ACTOR, "B3", "standby")["status"] == "standby"
    assert blower_opt.set_blower_status(blowers, ACTOR, "B3", "standby")["status"] == "standby"
    blower_opt.set_blower_status(blowers, ACTOR, "B3", "maintenance")
    blower_opt.set_blower_status(blowers, ACTOR, "B3", "retired")
    with pytest.raises(DomainError) as exc:
        blower_opt.set_blower_status(blowers, ACTOR, "B3", "in_service")
    assert exc.value.code == "invalid_transition"
    with pytest.raises(DomainError) as exc:
        blower_opt.create_blower(blowers, ACTOR, "B1", "NORTH", "Copy", 1000.0, 50.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        blower_opt.create_blower(blowers, ACTOR, "B9", "NOWHERE", "Ghost", 1000.0, 50.0)
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError) as exc:
        blower_opt.create_blower(
            blowers, ACTOR, "B9", "NORTH", "Bad", 1000.0, 50.0, min_turndown_pct=101.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        blower_opt.create_blower(blowers, None, "B9", "NORTH", "Bad", 1000.0, 50.0)
    assert exc.value.code == "actor_required"


def test_observation_derives_transfer_and_specific_energy(blowers: Store) -> None:
    row = observe(blowers, "O1", "2026-03-01", 2600.0, 150.0, 2.0, 3000.0, 300.0)
    assert row["energy_kwh"] == 3600.0
    assert row["air_nm3"] == 62400.0
    assert row["oxygen_supplied_kg"] == 18720.0
    assert row["oxygen_demand_kg"] == 4671.0
    assert row["ote_pct"] == 24.95
    assert row["kwh_per_kg_o2"] == 0.7707
    assert row["kwh_per_kg_bod"] == 1.2
    assert row["kwh_per_kg_nitrogen"] == 12.0
    assert row["kwh_per_nm3_air"] == 0.05769
    assert row["energy_cost_cents"] == 45000
    assert row["airflow_load_pct"] == 65.0
    assert row["power_load_pct"] == 75.0
    assert row["do_saturation_mg_l"] == 10.034
    assert row["do_saturation_pct"] == 19.93
    assert row["problems"] == []
    over = observe(blowers, "O2", "2026-03-02", 3800.0, 190.0, 3.4, 3000.0, 300.0)
    assert over["problems"] == ["over_aeration"]
    assert over["ote_pct"] == 17.07


def test_observation_problem_flags(blowers: Store) -> None:
    under = observe(blowers, "O1", "2026-03-01", 1000.0, 40.0, 0.6, 3000.0, 300.0)
    assert under["problems"] == [
        "under_aeration",
        "below_turndown",
        "implausible_transfer_efficiency",
    ]
    assert under["ote_pct"] == 64.88
    above = observe(blowers, "O2", "2026-03-02", 4500.0, 220.0, 2.0, 100.0, 10.0)
    assert above["problems"] == [
        "above_rated_airflow",
        "above_rated_power",
        "low_transfer_efficiency",
        "high_specific_energy",
    ]
    off = observe(blowers, "O3", "2026-03-03", 0.0, 10.0, 0.5, 1000.0, 0.0)
    assert off["problems"] == ["under_aeration", "blower_off_with_load", "power_without_air"]
    assert off["ote_pct"] is None
    assert off["kwh_per_kg_bod"] == 0.24
    assert off["kwh_per_kg_nitrogen"] is None
    idle = observe(blowers, "O4", "2026-03-04", 2000.0, 0.0, 2.0, 0.0, 0.0)
    assert idle["problems"] == ["air_without_load", "air_without_power", "low_transfer_efficiency"]
    assert idle["kwh_per_kg_o2"] is None
    listed = blower_opt.list_observations(blowers, "NORTH", "B1", "2026-03-02", "2026-03-03")
    assert [row["code"] for row in listed] == ["O2", "O3"]


def test_observation_refusals(blowers: Store) -> None:
    observe(blowers, "O1", "2026-03-01", 2600.0, 150.0, 2.0, 3000.0, 300.0)
    with pytest.raises(DomainError) as exc:
        observe(blowers, "O1", "2026-03-02", 2600.0, 150.0, 2.0, 3000.0, 300.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        observe(blowers, "O2", "2026-03-01", 2600.0, 150.0, 2.0, 3000.0, 300.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        observe(blowers, "O2", "2026-03-02", 2600.0, 150.0, 21.0, 3000.0, 300.0)
    assert exc.value.code == "invalid_input"
    blower_opt.set_blower_status(blowers, ACTOR, "B2", "maintenance")
    with pytest.raises(DomainError) as exc:
        observe(blowers, "O2", "2026-03-02", 2000.0, 90.0, 2.0, 2000.0, 200.0, blower="B2")
    assert exc.value.code == "conflict"


def test_setpoint_from_load_temperature_and_srt(blowers: Store) -> None:
    # Only B1 in service for a clean capacity/efficiency basis.
    blower_opt.set_blower_status(blowers, ACTOR, "B2", "maintenance")
    blower_opt.set_blower_status(blowers, ACTOR, "B3", "maintenance")
    result = blower_reports.recommend_setpoint(
        blowers, "NORTH", 3000.0, 300.0, 15.0, tariff_millicents_per_kwh=12500
    )
    assert result["oxygen_demand_kg_d"] == 4671.0
    assert result["nitrification_do_mg_l"] == pytest.approx(0.182, abs=0.01)
    assert result["recommended_do_mg_l"] == 0.8
    assert result["required_airflow_nm3_h"] == 2595.0
    assert result["available_capacity_nm3_h"] == 4000.0
    assert result["capacity_covers_load"] is True
    assert result["estimated_power_kw"] == 129.75
    assert result["estimated_energy_kwh_d"] == 3114.0
    assert result["estimated_cost_cents_d"] == 38925
    assert result["flags"] == []
    assert result["partial"] is False
    over = blower_reports.recommend_setpoint(
        blowers, "NORTH", 3000.0, 300.0, 15.0, current_do_mg_l=2.0, tariff_millicents_per_kwh=12500
    )
    assert over["flags"] == ["over_aeration"]
    assert over["estimated_saving_pct"] == pytest.approx(13.0, abs=0.1)
    assert over["estimated_saving_kwh_d"] == pytest.approx(465.0, abs=2.0)
    assert over["estimated_saving_cents_d"] == pytest.approx(5813, abs=30)
    under = blower_reports.recommend_setpoint(
        blowers, "NORTH", 3000.0, 300.0, 15.0, current_do_mg_l=0.5
    )
    assert under["flags"] == ["under_aeration"]
    near = blower_reports.recommend_setpoint(
        blowers, "NORTH", 3000.0, 300.0, 15.0, current_do_mg_l=0.85
    )
    assert near["flags"] == ["do_near_setpoint"]


def test_setpoint_edge_cases(blowers: Store) -> None:
    cold = blower_reports.recommend_setpoint(blowers, "NORTH", 3000.0, 300.0, 5.0, srt_days=2.0)
    assert cold["recommended_do_mg_l"] is None
    assert cold["flags"] == ["nitrification_not_sustainable_at_srt"]
    assert cold["partial"] is True
    carbon = blower_reports.recommend_setpoint(blowers, "NORTH", 1000.0, 0.0, 20.0)
    assert carbon["nitrification_do_mg_l"] is None
    assert carbon["recommended_do_mg_l"] == 0.8
    idle = blower_reports.recommend_setpoint(blowers, "NORTH", 0.0, 0.0, 20.0)
    assert idle["recommended_do_mg_l"] == 0.3
    assert idle["flags"] == ["no_load"]
    assert idle["partial"] is True
    huge = blower_reports.recommend_setpoint(blowers, "NORTH", 20000.0, 2000.0, 20.0)
    assert "required_airflow_above_capacity" in huge["flags"]
    assert huge["capacity_covers_load"] is False
    steep = blower_reports.recommend_setpoint(blowers, "NORTH", 1000.0, 300.0, 10.0, srt_days=3.0)
    assert "setpoint_near_saturation" in steep["flags"]
    assert steep["recommended_do_mg_l"] > steep["do_saturation_mg_l"]
    plants.create_plant(blowers, ACTOR, "SOUTH", "South Works", 20000.0)
    bare = blower_reports.recommend_setpoint(blowers, "SOUTH", 1000.0, 100.0, 15.0)
    assert bare["flags"] == ["no_blowers_registered"]
    assert bare["design_ote_pct_used"] == 25.0
    assert bare["estimated_power_kw"] is None
    assert bare["capacity_covers_load"] is None
    assert bare["partial"] is True
    with pytest.raises(DomainError) as exc:
        blower_reports.recommend_setpoint(blowers, "NORTH", -1.0, 0.0, 15.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        blower_reports.recommend_setpoint(blowers, "NORTH", 0.0, 0.0, 41.0)
    assert exc.value.code == "invalid_input"


def test_staging_picks_cheapest_feasible_combination(blowers: Store) -> None:
    result = blower_reports.staging_analysis(
        blowers, "NORTH", 2600.0, current_blowers="B1", tariff_millicents_per_kwh=12500
    )
    assert result["rated_capacity_nm3_h"] == 9000.0
    assert result["minimum_stable_airflow_nm3_h"] == 900.0
    assert result["plant_turndown_ratio"] == 2.571
    assert result["feasible_combinations"] == 3
    recommended = result["recommended"]
    assert [entry["code"] for entry in recommended["blowers"]] == ["B2"]
    assert recommended["blowers"][0]["airflow_nm3_h"] == 2600.0
    assert recommended["blowers"][0]["load_pct"] == 86.67
    assert recommended["total_power_kw"] == 107.2
    assert recommended["energy_kwh_d"] == 2572.8
    assert recommended["cost_cents_d"] == 32160
    assert result["current"]["total_power_kw"] == 144.0
    assert result["current"]["feasible"] is True
    assert result["saving_kwh_d"] == 883.2
    assert result["saving_cents_d"] == 11040
    assert result["flags"] == ["restaging_saves_energy"]
    assert result["partial"] is False
    optimal = blower_reports.staging_analysis(blowers, "NORTH", 2600.0, current_blowers="B2")
    assert optimal["saving_kwh_d"] == 0.0
    assert optimal["flags"] == []


def test_staging_infeasible_and_refusals(blowers: Store) -> None:
    low = blower_reports.staging_analysis(blowers, "NORTH", 500.0)
    assert low["recommended"] is None
    assert low["flags"] == ["below_minimum_turndown"]
    assert low["partial"] is True
    high = blower_reports.staging_analysis(blowers, "NORTH", 9500.0)
    assert high["flags"] == ["required_airflow_above_capacity"]
    current = blower_reports.staging_analysis(blowers, "NORTH", 2600.0, current_blowers="B3")
    assert current["current"] == {"blowers": ["B3"], "feasible": False}
    assert "current_staging_infeasible" in current["flags"]
    assert current["partial"] is True
    plants.create_plant(blowers, ACTOR, "SOUTH", "South Works", 20000.0)
    bare = blower_reports.staging_analysis(blowers, "SOUTH", 1000.0)
    assert bare["flags"] == ["no_blowers_registered"]
    assert bare["plant_turndown_ratio"] is None
    with pytest.raises(DomainError) as exc:
        blower_reports.staging_analysis(blowers, "NORTH", 2600.0, current_blowers="B1,B1")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        blower_reports.staging_analysis(blowers, "NORTH", 2600.0, current_blowers="B9")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        blower_reports.staging_analysis(blowers, "NORTH", 0.0)
    assert exc.value.code == "invalid_input"


def test_summary_trend_and_compare(blowers: Store) -> None:
    observe(blowers, "O1", "2026-03-01", 2600.0, 150.0, 2.0, 3000.0, 300.0)
    observe(blowers, "O2", "2026-03-02", 3800.0, 190.0, 3.4, 3000.0, 300.0)
    observe(blowers, "O3", "2026-04-01", 2000.0, 80.0, 1.8, 2000.0, 200.0, blower="B2")
    summary = blower_summary.aeration_summary(blowers, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["observations"] == 2
    assert summary["energy_kwh"] == 8160.0
    assert summary["oxygen_demand_kg"] == 9342.0
    assert summary["ote_pct"] == 20.27
    assert summary["kwh_per_kg_o2"] == 0.8735
    assert summary["kwh_per_kg_bod"] == 1.36
    assert summary["kwh_per_kg_nitrogen"] == 13.6
    assert summary["energy_cost_cents"] == 102000
    assert summary["mean_do_mg_l"] == 2.7
    assert summary["over_aerated_days"] == 1
    assert summary["under_aerated_days"] == 0
    assert summary["problem_counts"] == {"over_aeration": 1}
    assert summary["problem_days"] == ["2026-03-02"]
    assert summary["most_efficient_blower"] == "B1"
    assert summary["partial"] is False
    trend = blower_summary.aeration_trend(blowers, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][1]["observations"] == 1
    assert trend["partial"] is False
    plants.create_plant(blowers, ACTOR, "SOUTH", "South Works", 20000.0)
    blower_opt.create_blower(blowers, ACTOR, "S1", "SOUTH", "South 1", 4000.0, 200.0)
    observe(blowers, "O9", "2026-03-05", 2600.0, 100.0, 2.0, 3000.0, 300.0, blower="S1")
    compared = blower_summary.compare_aeration_plants(blowers, "2026-03-01", "2026-03-31")
    assert compared["most_efficient_plant"] == "SOUTH"
    assert [row["plant_code"] for row in compared["plants"]] == ["SOUTH", "NORTH"]
    assert compared["partial"] is False
    empty = blower_summary.aeration_summary(blowers, "SOUTH", "2026-05-01", "2026-05-31")
    assert empty["observations"] == 0
    assert empty["kwh_per_kg_o2"] is None
    assert empty["partial"] is True
