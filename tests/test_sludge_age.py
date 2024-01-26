"""Sludge age: SRT maths, wasting plan, problem days."""

from __future__ import annotations

import pytest

from settlepoint import plants, sludge_age
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    sludge_age.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-01",
        10000.0,
        3000.0,
        200.0,
        20000.0,
        mlvss_mg_l=2100.0,
        waste_solids_mg_l=8000.0,
        effluent_tss_mg_l=15.0,
        influent_bod_kg=4200.0,
        svi_ml_g=110.0,
    )
    sludge_age.record_reading(
        store,
        ACTOR,
        "NORTH",
        "2026-03-02",
        10000.0,
        2800.0,
        600.0,
        21000.0,
        mlvss_mg_l=1960.0,
        waste_solids_mg_l=8000.0,
        effluent_tss_mg_l=20.0,
        influent_bod_kg=4300.0,
        svi_ml_g=180.0,
    )
    return store


def test_srt_counts_all_solids_leaving(seeded: Store) -> None:
    days = {day["read_on"]: day for day in sludge_age.list_readings(seeded, "NORTH")}
    good = days["2026-03-01"]
    assert good["solids_inventory_kg"] == pytest.approx(30000.0)
    assert good["wasted_solids_kg"] == pytest.approx(1600.0)
    assert good["effluent_solids_kg"] == pytest.approx(300.0)
    assert good["srt_days"] == pytest.approx(15.79, abs=0.01)
    assert good["volatile_fraction_pct"] == pytest.approx(70.0)
    assert good["food_to_mass_ratio"] == pytest.approx(0.2)
    assert good["performing"] is True
    bad = days["2026-03-02"]
    assert "srt_below_nitrification_minimum" in bad["problems"]
    assert "bulking_risk_svi_high" in bad["problems"]


def test_mlvss_cannot_exceed_mlss(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        sludge_age.record_reading(
            store, ACTOR, "NORTH", "2026-03-01", 10000.0, 3000.0, 200.0, 20000.0, mlvss_mg_l=4000.0
        )


def test_summary_trend_and_wasting_plan(seeded: Store) -> None:
    summary = sludge_age.sludge_age_summary(seeded, "NORTH")
    assert summary["days"] == 2
    assert summary["low_srt_days"] == ["2026-03-02"]
    assert summary["bulking_days"] == ["2026-03-02"]
    trend = sludge_age.sludge_age_trend(seeded, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    plan = sludge_age.wasting_plan(seeded, "NORTH", 14.0)
    assert plan["based_on"] == "2026-03-02"
    assert plan["inventory_kg"] == pytest.approx(28000.0)
    assert plan["required_solids_leaving_kg_per_day"] == pytest.approx(2000.0)
    assert plan["waste_flow_m3d"] == pytest.approx(197.5)
    plants.create_plant(seeded, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = sludge_age.compare_plants(seeded, "2026-03-01", "2026-03-31")
    assert compared["highest_srt"] == "NORTH"
    assert compared["partial"] is True
