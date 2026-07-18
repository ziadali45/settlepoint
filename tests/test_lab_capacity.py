"""Laboratory capacity: effective capacity, forecast, costing."""

from __future__ import annotations

import pytest

from settlepoint import (
    lab_analysts,
    lab_capacity,
    lab_capacity_cost,
    lab_capacity_plan,
    lab_sla,
    sampling,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed(store: Store) -> None:
    lab_capacity.create_resource(
        store, ACTOR, "ICP1", "NORTH", "ICP-MS", "instrument", "metals", 40
    )
    lab_capacity.create_resource(
        store, ACTOR, "BENCH1", "NORTH", "Nutrient bench", "bench", "nutrients", 10
    )
    lab_analysts.create_analyst(
        store, ACTOR, "ANA1", "NORTH", "Ana", 25, analyst_overtime_per_hour="30.00"
    )
    lab_analysts.set_analyst_skill(
        store, ACTOR, "ANA1", "metals", 3, "2026-01-01", skill_expires_on="2026-12-31"
    )
    lab_analysts.create_analyst(store, ACTOR, "ANA2", "NORTH", "Ben", 1)
    lab_analysts.set_analyst_skill(store, ACTOR, "ANA2", "nutrients", 2, "2026-01-01")


def test_effective_capacity_is_the_binding_side(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    capacities = lab_capacity_plan.group_capacities(store, "NORTH", "2026-03-01")
    assert capacities["metals"]["resource_capacity"] == 40
    assert capacities["metals"]["analyst_capacity"] == 25
    assert capacities["metals"]["effective_capacity"] == 25
    assert capacities["metals"]["bottleneck"] == "analyst"
    assert capacities["solids"]["effective_capacity"] == 0
    assert capacities["solids"]["bottleneck"] == "none"
    expired = lab_capacity_plan.group_capacities(store, "NORTH", "2027-01-01")
    assert expired["metals"]["analyst_capacity"] == 0
    analyst = lab_analysts.get_analyst(store, "ANA1")
    assert analyst["overtime_cents_per_hour"] == 3000
    assert analyst["skills"][0]["proficiency"] == 3
    resources = [row["code"] for row in lab_capacity.list_resources(store, "NORTH")]
    assert resources == ["ICP1", "BENCH1"]
    analysts = [row["code"] for row in lab_analysts.list_analysts(store, "NORTH")]
    assert analysts == ["ANA1", "ANA2"]


def test_forecast_cost_and_what_if_exact(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    for index in range(3):
        sampling.create_schedule(
            store, ACTOR, f"S{index}", "NORTH", "effluent", "ammonia_n", 1, "2026-03-01"
        )
    forecast = lab_capacity_plan.forecast_demand(store, "NORTH", "2026-03-01", "2026-03-07")
    assert forecast["demand_samples"] == 21
    assert forecast["capacity_samples"] == 7
    assert forecast["utilisation_pct"] == 300.0
    assert forecast["excess_samples"] == 14
    assert forecast["bottleneck_group"] == "nutrients"
    group = next(g for g in forecast["groups"] if g["method_group"] == "nutrients")
    assert group["peak_day_demand"] == 3
    assert group["peak_utilisation_pct"] == 300.0
    cost = lab_capacity_cost.cost_compare(
        store, "NORTH", "2026-03-01", "2026-03-07", "2.00", "5.00"
    )
    assert cost["overtime_total_cents"] == 2800
    assert cost["outsource_total_cents"] == 7000
    assert cost["saving_cents"] == 4200
    assert cost["overtime_hours"] == 2.8
    assert cost["recommendation"] == "overtime"
    what_if = lab_capacity_cost.what_if(
        store,
        "NORTH",
        "2026-03-01",
        "2026-03-07",
        "nutrients",
        add_analyst_capacity=2,
        outsource_per_sample="5.00",
    )
    assert what_if["effective_capacity_after"] == 3
    assert what_if["excess_after"] == 0
    assert what_if["outsource_avoided_cents"] == 7000
    useless = lab_capacity_cost.what_if(
        store, "NORTH", "2026-03-01", "2026-03-07", "nutrients", add_resource_capacity=50
    )
    assert useless["excess_after"] == 14
    assert useless["bottleneck_after"] == "analyst"


def test_recorded_days(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    lab_analysts.record_shift(store, ACTOR, "SH1", "ANA1", "2026-03-02", "day", 8.0)
    with pytest.raises(DomainError) as exc:
        lab_analysts.record_shift(store, ACTOR, "SH2", "ANA1", "2026-03-02", "day", 8.0)
    assert exc.value.code == "conflict"
    day = lab_capacity.record_capacity_day(
        store,
        ACTOR,
        "D1",
        "NORTH",
        "metals",
        "2026-03-02",
        50,
        40,
        10,
        day_overtime="120.00",
        outsourced_samples=5,
        day_outsource_cost="25.00",
    )
    assert day["completion_pct"] == 80.0
    with pytest.raises(DomainError) as exc:
        lab_capacity.record_capacity_day(
            store, ACTOR, "D2", "NORTH", "metals", "2026-03-02", 1, 1, 0
        )
    assert exc.value.code == "conflict"
    utilisation = lab_capacity_plan.utilisation(store, "NORTH", "2026-03-01", "2026-03-31")
    assert utilisation["utilisation_pct"] == 200.0
    assert utilisation["over_capacity_groups"] == ["metals"]
    summary = lab_capacity_cost.capacity_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["completion_pct"] == 80.0
    assert summary["relief_cents"] == 14500
    assert summary["by_group"][0]["method_group"] == "metals"
    trend = lab_capacity_cost.capacity_trend(store, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["best_month"] == "2026-03"
    compare = lab_capacity_cost.compare_capacity(store, "2026-03-01", "2026-03-31")
    assert compare["best_completion"] == "NORTH"
    assert compare["partial"] is False


def test_backlog_ageing_groups_open_jobs(store: Store, plant: dict[str, object]) -> None:
    lab_sla.create_policy(store, ACTOR, "P1", "NORTH", "Routine", "routine", 48.0, "2026-01-01")
    lab_sla.receive_job(
        store, ACTOR, "J1", "NORTH", "SMP1", "ammonia_n", "routine", "2026-03-01T08:00:00Z"
    )
    lab_sla.receive_job(
        store, ACTOR, "J2", "NORTH", "SMP2", "bod5", "routine", "2026-03-09T08:00:00Z"
    )
    backlog = lab_capacity_plan.backlog_ageing(store, "NORTH", "2026-03-10T08:00:00Z")
    assert backlog["open_jobs"] == 2
    assert backlog["overdue"] == 1
    groups = {group["method_group"]: group for group in backlog["groups"]}
    assert groups["nutrients"]["age_buckets"]["over_7d"] == 1
    assert groups["nutrients"]["oldest_age_hours"] == 216.0
    assert groups["organics"]["age_buckets"]["1_to_3d"] == 1
    with pytest.raises(DomainError) as exc:
        lab_capacity_plan.forecast_demand(store, "NORTH", "2026-03-01", "2027-03-02")
    assert exc.value.code == "invalid_input"
