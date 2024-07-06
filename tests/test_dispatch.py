"""CHP dispatch: units, curves, merit order and priced plans."""

from __future__ import annotations

import pytest

from settlepoint import dispatch, dispatch_outcomes, dispatch_plan, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def add_unit(store: Store, code: str = "CHP1", **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "min_load_pct": 50.0,
        "min_run_hours": 2,
        "start_cost_cents": 500,
        "heat_ratio": 1.0,
    }
    kwargs.update(overrides)
    unit = dispatch.create_unit(store, ACTOR, code, "NORTH", f"Engine {code}", 100.0, **kwargs)  # type: ignore[arg-type]
    dispatch.set_curve(store, ACTOR, code, [(50.0, 30.0), (100.0, 40.0)])
    return unit


def make_plan(
    store: Store, code: str = "PLAN1", gas: float = 167.17, **overrides: object
) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "heat_demand_kwh": 2400.0,
        "site_demand_kwh": 2400.0,
        "import_mc": 20000,
        "export_mc": 5000,
        "heat_mc": 3000,
    }
    kwargs.update(overrides)
    return dispatch_plan.create_plan(store, ACTOR, code, "NORTH", "2026-03-02", gas, 60.0, **kwargs)  # type: ignore[arg-type]


def test_unit_registry_and_curve_rules(store: Store, plant: dict[str, object]) -> None:
    unit = dispatch.create_unit(
        store,
        ACTOR,
        "CHP1",
        "NORTH",
        "Engine 1",
        100.0,
        min_load_pct=50.0,
        min_run_hours=2,
        start_cost_cents=500,
        heat_ratio=1.0,
    )
    assert unit["dispatchable"] is False
    assert unit["min_load_kw"] == 50.0
    assert unit["full_load_efficiency_pct"] is None
    with pytest.raises(DomainError) as duplicate:
        dispatch.create_unit(store, ACTOR, "CHP1", "NORTH", "Again", 50.0)
    assert duplicate.value.code == "duplicate"
    with pytest.raises(DomainError, match="cover the minimum load"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(60.0, 32.0), (100.0, 40.0)])
    with pytest.raises(DomainError, match="full load"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(50.0, 30.0), (90.0, 38.0)])
    with pytest.raises(DomainError, match="strictly increase"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(100.0, 40.0), (50.0, 30.0)])
    dressed = dispatch.set_curve(store, ACTOR, "CHP1", dispatch.parse_curve("50:30,100:40"))
    assert dressed["dispatchable"] is True
    assert dressed["full_load_efficiency_pct"] == 40.0
    points = dressed["curve"]
    assert dispatch.efficiency_at(points, 75.0) == 35.0
    assert dispatch.efficiency_at(points, 25.0) == 30.0
    with pytest.raises(DomainError, match="load_pct:efficiency_pct"):
        dispatch.parse_curve("50-30,100:40")
    with pytest.raises(DomainError) as transition:
        dispatch.set_unit_status(store, ACTOR, "CHP1", "in_service")
    assert transition.value.code == "invalid_transition"
    assert dispatch.set_unit_status(store, ACTOR, "CHP1", "standby")["status"] == "standby"
    assert [u["code"] for u in dispatch.list_units(store, "NORTH", "standby")] == ["CHP1"]
    with pytest.raises(DomainError):
        dispatch.create_unit(store, None, "CHP2", "NORTH", "No actor", 50.0)
    with pytest.raises(DomainError, match="heat_ratio"):
        dispatch.create_unit(store, ACTOR, "CHP2", "NORTH", "Too hot", 50.0, heat_ratio=4.0)


def test_flat_price_plan_exact_totals(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    plan = make_plan(store)
    assert [slot["hour"] for slot in plan["slots"]] == [0, 1, 2, 3]  # type: ignore[attr-defined]
    assert plan["generation_kwh"] == 400.0
    assert plan["heat_useful_kwh"] == 400.0
    assert plan["unmet_heat_kwh"] == 2000.0
    assert plan["gas_used_m3"] == pytest.approx(167.168, abs=0.001)
    assert plan["import_kwh"] == 2000.0
    assert plan["export_kwh"] == 0.0
    assert plan["start_count"] == 1
    assert plan["import_cost_cents"] == 40000
    assert plan["heat_value_cents"] == 1200
    assert plan["net_cents"] == -39300
    assert plan["baseline_import_cost_cents"] == 48000
    assert plan["problems"] == ["unmet_heat"]
    assert plan["partial"] is False
    shown = dispatch_plan.get_plan(store, "PLAN1")
    assert shown["net_cents"] == -39300
    assert len(shown["slots"]) == 4  # type: ignore[arg-type]
    assert dispatch_plan.list_plans(store, "NORTH")[0]["has_actual"] == 0


def test_peak_window_takes_gas_first(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    plan = make_plan(store, gas=83.584, peak_mc=40000, peak_start=17, peak_end=19)
    assert [slot["hour"] for slot in plan["slots"]] == [17, 18]  # type: ignore[attr-defined]
    assert plan["generation_kwh"] == 200.0
    # Generation covers both peak hours; the other 2200 kWh import at 20c.
    assert plan["import_cost_cents"] == 44000
    assert plan["baseline_import_cost_cents"] == 52000


def test_minimum_load_and_start_cost_can_veto_a_plan(
    store: Store, plant: dict[str, object]
) -> None:
    add_unit(store)
    starved = make_plan(store, "PLAN-SMALL", gas=10.0)
    assert starved["generation_kwh"] == 0.0
    assert starved["partial"] is True
    assert "no_generation" in starved["problems"]  # type: ignore[operator]
    dispatch.create_unit(
        store,
        ACTOR,
        "CHP9",
        "NORTH",
        "Costly starter",
        100.0,
        min_load_pct=50.0,
        min_run_hours=1,
        start_cost_cents=100000,
        heat_ratio=1.0,
    )
    dispatch.set_curve(store, ACTOR, "CHP9", [(50.0, 30.0), (100.0, 40.0)])
    dispatch.set_unit_status(store, ACTOR, "CHP1", "standby")
    vetoed = make_plan(store, "PLAN-VETO")
    assert vetoed["generation_kwh"] == 0.0
    assert vetoed["start_count"] == 0


def test_short_block_dropped_when_minimum_run_cannot_be_met(
    store: Store, plant: dict[str, object]
) -> None:
    add_unit(store)
    plan = make_plan(store, gas=111.445, peak_mc=40000, peak_start=17, peak_end=19)
    assert [slot["hour"] for slot in plan["slots"]] == [17, 18]  # type: ignore[attr-defined]
    assert plan["generation_kwh"] == 200.0
    assert plan["gas_remaining_m3"] == pytest.approx(27.861, abs=0.01)


def test_merit_order_prefers_efficient_unit(store: Store, plant: dict[str, object]) -> None:
    add_unit(store, "CHP1", min_run_hours=1, start_cost_cents=0)
    dispatch.create_unit(
        store,
        ACTOR,
        "CHP2",
        "NORTH",
        "Older engine",
        100.0,
        min_load_pct=50.0,
        min_run_hours=1,
        start_cost_cents=0,
        heat_ratio=1.0,
    )
    dispatch.set_curve(store, ACTOR, "CHP2", [(50.0, 25.0), (100.0, 30.0)])
    plan = make_plan(store, gas=41.792)
    assert [(s["unit_code"], s["hour"]) for s in plan["slots"]] == [("CHP1", 0)]  # type: ignore[attr-defined]
    assert plan["generation_kwh"] == 100.0


def test_plan_refusals(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as conflict:
        make_plan(store)
    assert conflict.value.code == "conflict"
    dispatch.create_unit(store, ACTOR, "CHP1", "NORTH", "No curve yet", 100.0)
    with pytest.raises(DomainError, match="efficiency curve"):
        make_plan(store)
    dispatch.set_curve(store, ACTOR, "CHP1", [(50.0, 30.0), (100.0, 40.0)])
    dispatch.create_unit(store, ACTOR, "CHP2", "NORTH", "Curveless", 50.0)
    plan = make_plan(store)
    assert plan["excluded_units"] == ["CHP2"]
    with pytest.raises(DomainError) as duplicate:
        make_plan(store)
    assert duplicate.value.code == "duplicate"
    with pytest.raises(DomainError, match="come together"):
        make_plan(store, "PLAN2", peak_mc=40000)
    with pytest.raises(DomainError, match="inside the day"):
        make_plan(store, "PLAN2", peak_mc=40000, peak_start=20, peak_end=20)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    with pytest.raises(DomainError, match="efficiency curve"):
        dispatch_plan.create_plan(
            store,
            ACTOR,
            "PLAN3",
            "SOUTH",
            "2026-03-02",
            100.0,
            60.0,
            100.0,
            100.0,
            20000,
            5000,
            3000,
        )


def test_actual_variance_within_and_beyond_tolerance(
    store: Store, plant: dict[str, object]
) -> None:
    add_unit(store)
    make_plan(store)
    missing = dispatch_outcomes.variance(store, "PLAN1")
    assert missing["partial"] is True
    assert missing["problems"] == ["actual_missing"]
    scored = dispatch_outcomes.record_actual(
        store, ACTOR, "PLAN1", 167.168, 360.0, 360.0, 2040.0, 0.0, 1, start_cost_cents=500
    )
    assert scored["generation_variance_pct"] == -10.0
    assert scored["gas_variance_pct"] == 0.0
    assert scored["heat_variance_pct"] == -10.0
    assert scored["actual_net_cents"] == -40220
    assert scored["net_variance_cents"] == -920
    assert scored["within_tolerance"] is True
    assert scored["partial"] is False
    with pytest.raises(DomainError) as duplicate:
        dispatch_outcomes.record_actual(store, ACTOR, "PLAN1", 1.0, 1.0, 1.0, 0.0, 0.0, 1)
    assert duplicate.value.code == "duplicate"
    make_plan(store, "PLAN2")
    poor = dispatch_outcomes.record_actual(
        store, ACTOR, "PLAN2", 200.0, 300.0, 200.0, 2100.0, 0.0, 3, start_cost_cents=1500
    )
    assert poor["problems"] == ["generation_shortfall", "gas_overrun", "heat_shortfall"]
    assert poor["start_variance"] == 2
    assert poor["within_tolerance"] is False


def test_actual_refuses_impossible_output(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    make_plan(store)
    with pytest.raises(DomainError, match="exceeds the methane energy"):
        dispatch_outcomes.record_actual(store, ACTOR, "PLAN1", 10.0, 500.0, 0.0, 0.0, 0.0, 1)
    with pytest.raises(DomainError, match="starts"):
        dispatch_outcomes.record_actual(store, ACTOR, "PLAN1", 10.0, 5.0, 5.0, 0.0, 0.0, -1)
    with pytest.raises(DomainError):
        dispatch_outcomes.record_actual(store, None, "PLAN1", 10.0, 5.0, 5.0, 0.0, 0.0, 1)


def test_dispatch_summary_and_compare(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    make_plan(store)
    make_plan(store, "PLAN2")
    dispatch_outcomes.record_actual(
        store, ACTOR, "PLAN1", 167.168, 400.0, 400.0, 2000.0, 0.0, 1, start_cost_cents=500
    )
    summary = dispatch_outcomes.dispatch_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["plans"] == 2
    assert summary["actuals"] == 1
    assert summary["actual_coverage_pct"] == 50.0
    assert summary["planned_generation_kwh"] == 800.0
    assert summary["actual_generation_kwh"] == 400.0
    assert summary["planned_net_cents"] == -78600
    assert summary["net_cents_per_gas_m3"] == pytest.approx(-235.09, abs=0.01)
    assert summary["partial"] is True
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    compared = dispatch_outcomes.compare_plants(store, "2026-03-01", "2026-03-31")
    assert compared["best_net_value"] == "NORTH"
    assert compared["partial"] is True
    empty = dispatch_outcomes.dispatch_summary(store, "SOUTH", "2026-03-01", "2026-03-31")
    assert empty["plans"] == 0
    assert empty["net_cents_per_gas_m3"] is None
    assert empty["partial"] is True


def test_validation_branches(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError, match="min_load_pct"):
        dispatch.create_unit(store, ACTOR, "CHP1", "NORTH", "Engine", 100.0, min_load_pct=101.0)
    with pytest.raises(DomainError, match="whole number"):
        dispatch.create_unit(store, ACTOR, "CHP1", "NORTH", "Engine", 100.0, min_run_hours=1.5)  # type: ignore[arg-type]
    with pytest.raises(DomainError, match="between 1 and 24"):
        dispatch.create_unit(store, ACTOR, "CHP1", "NORTH", "Engine", 100.0, min_run_hours=25)
    add_unit(store)
    with pytest.raises(DomainError, match="cannot parse point"):
        dispatch.parse_curve("fifty:30,100:40")
    with pytest.raises(DomainError, match="at least two"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(100.0, 40.0)])
    with pytest.raises(DomainError, match="load_pct"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(50.0, 30.0), (110.0, 40.0)])
    with pytest.raises(DomainError, match="efficiency_pct"):
        dispatch.set_curve(store, ACTOR, "CHP1", [(50.0, 71.0), (100.0, 40.0)])
    with pytest.raises(DomainError, match="no efficiency curve"):
        dispatch.efficiency_at([], 50.0)
    points = dispatch.get_unit(store, "CHP1")["curve"]
    assert dispatch.efficiency_at(points, 110.0) == 40.0
    with pytest.raises(DomainError, match="methane_pct"):
        dispatch_plan.create_plan(
            store,
            ACTOR,
            "PLANX",
            "NORTH",
            "2026-03-02",
            100.0,
            101.0,
            100.0,
            100.0,
            20000,
            5000,
            3000,
        )
    with pytest.raises(DomainError, match="milli-cents"):
        make_plan(store, "PLANX", import_mc=-1)
    with pytest.raises(DomainError, match="whole number milli-cents"):
        make_plan(store, "PLANX", import_mc=1.5)  # type: ignore[arg-type]


def test_zero_value_and_zero_methane_plans(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    worthless = make_plan(store, "PLAN-ZERO", import_mc=0, export_mc=0, heat_mc=0)
    assert worthless["generation_kwh"] == 0.0
    no_methane = dispatch_plan.create_plan(
        store,
        ACTOR,
        "PLAN-NOGAS",
        "NORTH",
        "2026-03-03",
        500.0,
        0.0,
        2400.0,
        2400.0,
        20000,
        5000,
        3000,
    )
    assert no_methane["generation_kwh"] == 0.0
    assert no_methane["gas_remaining_m3"] == 500.0
    scored = dispatch_outcomes.record_actual(
        store, ACTOR, "PLAN-NOGAS", 0.0, 0.0, 0.0, 2400.0, 0.0, 0
    )
    assert scored["generation_variance_pct"] is None
    with pytest.raises(DomainError, match="start_cost_cents"):
        dispatch_outcomes.record_actual(
            store, ACTOR, "PLAN-ZERO", 0.0, 0.0, 0.0, 0.0, 0.0, 0, start_cost_cents=-1
        )


def test_minimum_run_extension_into_neighbour_hour(store: Store, plant: dict[str, object]) -> None:
    add_unit(store)
    plan = make_plan(
        store,
        heat_demand_kwh=0.0,
        import_mc=0,
        export_mc=0,
        heat_mc=0,
        peak_mc=40000,
        peak_start=17,
        peak_end=18,
    )
    assert [(s["hour"], s["load_kw"]) for s in plan["slots"]] == [  # type: ignore[attr-defined]
        (16, 50.0),
        (17, 100.0),
    ]
    assert plan["generation_kwh"] == 150.0
    assert plan["start_count"] == 1


def test_part_load_efficiency_can_veto_a_start(store: Store, plant: dict[str, object]) -> None:
    dispatch.create_unit(
        store,
        ACTOR,
        "CHP1",
        "NORTH",
        "Steep curve",
        100.0,
        min_load_pct=50.0,
        min_run_hours=1,
        heat_ratio=1.0,
    )
    dispatch.set_curve(store, ACTOR, "CHP1", [(50.0, 10.0), (100.0, 40.0)])
    plan = make_plan(store, gas=22.986)
    assert plan["generation_kwh"] == 0.0
