"""Nutrient removal: targets, verdicts, summary and dosing maths."""

from __future__ import annotations

import pytest

from settlepoint import nutrient_dosing, nutrients, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    nutrients.set_target(store, ACTOR, "TGT-2026", "NORTH", "2026-01-01", 10.0, 1.0, 2.0)
    nutrients.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        20000.0,
        45.0,
        8.0,
        30.0,
        0.8,
        6.0,
        0.6,
        influent_cod_mg_l=360.0,
        temperature_c=16.0,
        alkalinity_mg_l=280.0,
        carbon_dose_kg=120.0,
        ferric_dose_kg=90.0,
    )
    nutrients.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        21000.0,
        48.0,
        14.0,
        32.0,
        3.5,
        6.5,
        1.8,
        influent_cod_mg_l=150.0,
        temperature_c=9.0,
        anoxic_do_mg_l=1.2,
        alkalinity_mg_l=180.0,
    )
    return store


def test_verdict_names_each_failure(seeded: Store) -> None:
    days = {day["read_on"]: day for day in nutrients.list_readings(seeded, "NORTH")}
    good = days["2026-03-01"]
    assert good["compliant"] is True
    assert good["tn_removal_pct"] == pytest.approx(82.2)
    assert good["tn_removed_kg"] == pytest.approx(740.0)
    assert good["cod_to_tn_ratio"] == pytest.approx(8.0)
    bad = days["2026-03-02"]
    assert bad["compliant"] is False
    for problem in (
        "effluent_tn_above_target",
        "effluent_tp_above_target",
        "effluent_ammonia_above_target",
        "carbon_limited_denitrification",
        "cold_nitrification_risk",
        "anoxic_zone_aerated",
    ):
        assert problem in bad["problems"]


def test_target_in_force_changes_with_date(store: Store, plant: dict[str, object]) -> None:
    nutrients.set_target(store, ACTOR, "OLD", "NORTH", "2025-01-01", 15.0, 2.0, 5.0)
    nutrients.set_target(store, ACTOR, "NEW", "NORTH", "2026-06-01", 10.0, 1.0, 2.0)
    assert nutrients.target_on(store, "NORTH", "2026-05-31")["code"] == "OLD"  # type: ignore[index]
    assert nutrients.target_on(store, "NORTH", "2026-06-01")["code"] == "NEW"  # type: ignore[index]
    assert nutrients.target_on(store, "NORTH", "2024-12-31") is None
    with pytest.raises(DomainError):
        nutrients.set_target(store, ACTOR, "NEW", "NORTH", "2027-01-01", 9.0, 1.0, 2.0)


def test_ammonia_cannot_exceed_total_nitrogen(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        nutrients.record_reading(
            store, ACTOR, "NORTH", "2026-03-01", 1000.0, 20.0, 5.0, 25.0, 1.0, 5.0, 0.5
        )


def test_summary_is_load_weighted(seeded: Store) -> None:
    summary = nutrients.nutrient_summary(seeded, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["days"] == 2
    assert summary["compliant_days"] == 1
    assert summary["tn_breach_days"] == ["2026-03-02"]
    assert summary["carbon_limited_days"] == ["2026-03-02"]
    assert summary["carbon_dose_kg"] == pytest.approx(120.0)
    assert summary["partial"] is False
    empty = nutrients.nutrient_summary(seeded, "NORTH", "2027-01-01", "2027-01-31")
    assert empty["partial"] is True
    assert empty["tn_removal_pct"] is None


def test_trend_compare_and_cold_outlook(seeded: Store) -> None:
    trend = nutrients.nutrient_trend(seeded, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    plants.create_plant(seeded, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = nutrients.compare_plants(seeded, "2026-03-01", "2026-03-31")
    assert compared["best_tn_removal"] == "NORTH"
    assert compared["partial"] is True
    outlook = nutrient_dosing.cold_weather_outlook(seeded, "NORTH", 10.0)
    assert outlook["similar_days"] == 1
    assert outlook["worst_effluent_ammonia_mg_l"] == pytest.approx(3.5)
    assert nutrient_dosing.cold_weather_outlook(seeded, "NORTH", 30.0)["partial"] is True


def test_dosing_plan_stoichiometry() -> None:
    plan = nutrient_dosing.dosing_plan(
        20000.0, 45.0, 10.0, 100.0, 6.0, 0.5, alkalinity_mg_l=200.0, ammonia_mg_l=30.0
    )
    assert plan["nitrogen_to_remove_mg_l"] == pytest.approx(35.0)
    assert plan["cod_needed_mg_l"] == pytest.approx(157.5)
    assert plan["cod_shortfall_mg_l"] == pytest.approx(57.5)
    assert plan["carbon_as_cod_kg_per_day"] == pytest.approx(1150.0)
    assert plan["ferric_iron_kg_per_day"] > 0
    assert plan["alkalinity_topup_mg_l"] >= 0
    with pytest.raises(DomainError):
        nutrient_dosing.dosing_plan(20000.0, 10.0, 45.0, 100.0, 6.0, 0.5)
