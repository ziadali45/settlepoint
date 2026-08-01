"""Edge branches for chemical supply, pump energy and resilience."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from settlepoint import (
    assets,
    chem_supply,
    chem_supply_deliveries,
    chem_supply_risk,
    chem_supply_shortage,
    chemicals,
    plants,
    pump_energy,
    pump_energy_curves,
    pump_tariffs,
    resilience,
    resilience_options,
    resilience_plans,
)
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_coverage_branches import raises_code

TODAY = datetime.now(timezone.utc).date()
SOON = (TODAY + timedelta(days=10)).isoformat()


def seed_chemical(store: Store, code: str, stock: float, dose: float = 100.0) -> None:
    chemicals.create_chemical(store, ACTOR, code, code.title(), "kg")
    if stock + dose:
        chemicals.receive_stock(store, ACTOR, "NORTH", code, stock + dose)
    if dose:
        chemicals.dose_chemical(store, ACTOR, "NORTH", code, dose)


def seed_contract(
    store: Store,
    code: str,
    chemical: str,
    supplier: str,
    role: str = "primary",
    ends_on: str | None = None,
    lead_time_days: float | None = None,
) -> dict[str, object]:
    return chem_supply.create_contract(
        store,
        ACTOR,
        code,
        "NORTH",
        chemical,
        supplier,
        role,
        "1.50",
        "2026-01-01",
        ends_on=ends_on,
        lead_time_days=lead_time_days,
    )


def test_supplier_listing_and_contract_delivery_refusals(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    listed = chem_supply.list_suppliers(store)
    assert [(row["code"], row["contracts"], row["active_contracts"]) for row in listed] == [
        ("SUP1", 0, 0),
        ("SUP2", 0, 0),
    ]
    seed_chemical(store, "FERRIC", 1000.0)
    with raises_code("invalid_input"):
        seed_contract(store, "BAD", "FERRIC", "SUP1", ends_on="2025-12-31")
    contract = seed_contract(store, "CON1", "FERRIC", "SUP1", lead_time_days=2.5)
    assert contract["lead_time_days"] == 2.5
    assert contract["supplier_lead_time_days"] == 4.0
    assert contract["effective_lead_time_days"] == 2.5
    assert chem_supply.list_suppliers(store, "active")[0]["active_contracts"] == 1
    with raises_code("duplicate"):
        seed_contract(store, "CON1", "FERRIC", "SUP1")
    with raises_code("not_found"):
        chem_supply.get_contract(store, "GHOST")
    chem_supply.set_supplier_status(store, ACTOR, "SUP2", "suspended")
    assert [row["code"] for row in chem_supply.list_suppliers(store, "suspended")] == ["SUP2"]
    with raises_code("invalid_input"):
        chem_supply_deliveries.record_delivery(
            store,
            ACTOR,
            "BAD1",
            "CON1",
            "2026-03-05",
            "2026-03-06",
            10.0,
            delivered_on="2026-03-04",
        )
    with raises_code("invalid_input"):
        chem_supply_deliveries.record_delivery(
            store, ACTOR, "BAD2", "CON1", "2026-03-01", "2026-03-05", 10.0, accepted_qty=5.0
        )
    delivered = chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    assert (delivered["status"], delivered["fill_pct"], delivered["value_cents"]) == (
        "delivered",
        100.0,
        1500,
    )
    with raises_code("duplicate"):
        chem_supply_deliveries.record_delivery(
            store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0
        )
    chem_supply.set_contract_status(store, ACTOR, "CON1", "expired")
    with raises_code("conflict"):
        chem_supply_deliveries.record_delivery(
            store, ACTOR, "DLV2", "CON1", "2026-03-01", "2026-03-05", 10.0
        )


def test_risk_without_consumption_or_primary(store: Store, plant: dict[str, object]) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    seed_chemical(store, "LIME", 0.0, dose=0.0)
    seed_contract(store, "CON1", "LIME", "SUP1")
    with raises_code("conflict"):
        chem_supply_risk.reorder_point(
            store, "NORTH", "LIME", as_of=TODAY.isoformat(), window_days=10
        )
    risk = chem_supply_shortage.shortage_risk(
        store, "NORTH", "LIME", as_of=TODAY.isoformat(), window_days=10
    )
    assert risk["cover_days"] is None
    assert risk["primary_on_time_pct"] is None
    assert (risk["risk_score"], risk["risk_band"]) == (50.0, "high")
    assert [(f["factor"], f["points"]) for f in risk["factors"]] == [
        ("no_consumption_history", 15.0),
        ("not_dual_sourced", 25.0),
        ("no_delivery_history", 10.0),
    ]
    seed_chemical(store, "ALUM", 0.0, dose=0.0)
    seed_contract(store, "CON2", "ALUM", "SUP1", role="alternate", ends_on=SOON)
    dual = chem_supply_shortage.dual_sourcing_check(store, "NORTH", "ALUM", as_of=TODAY.isoformat())
    assert dual["dual_sourced"] is False
    assert dual["primary_contracts"] == []
    assert dual["alternate_contracts"] == ["CON2"]
    assert dual["expiring_contracts"] == ["CON2"]
    assert dual["problems"] == [
        "no_primary_contract",
        "single_supplier",
        "contract_expiring_within_30_days",
    ]
    orphan = chem_supply_shortage.shortage_risk(
        store, "NORTH", "ALUM", as_of=TODAY.isoformat(), window_days=10
    )
    assert (orphan["risk_score"], orphan["risk_band"]) == (60.0, "high")
    assert [(f["factor"], f["points"]) for f in orphan["factors"]] == [
        ("no_consumption_history", 15.0),
        ("not_dual_sourced", 25.0),
        ("contract_expiring", 10.0),
        ("no_delivery_history", 10.0),
    ]
    seed_chemical(store, "SODA", 0.0, dose=0.0)
    bare = chem_supply_shortage.shortage_risk(
        store, "NORTH", "SODA", as_of=TODAY.isoformat(), window_days=10
    )
    assert (bare["risk_score"], bare["risk_band"]) == (55.0, "high")
    assert [(f["factor"], f["points"]) for f in bare["factors"]] == [
        ("no_consumption_history", 15.0),
        ("not_dual_sourced", 25.0),
        ("no_primary_contract", 15.0),
    ]


def test_risk_cover_below_lead_and_below_fourteen_days(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    seed_chemical(store, "FERRIC", 20.0)
    seed_contract(store, "CON1", "FERRIC", "SUP1")
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    low = chem_supply_shortage.shortage_risk(
        store, "NORTH", "FERRIC", as_of=TODAY.isoformat(), window_days=10
    )
    assert (low["cover_days"], low["lead_time_days"], low["primary_on_time_pct"]) == (
        2.0,
        4.0,
        100.0,
    )
    assert (low["risk_score"], low["risk_band"]) == (65.0, "high")
    assert [f["factor"] for f in low["factors"]] == ["cover_below_lead_time", "not_dual_sourced"]
    seed_chemical(store, "ALUM", 100.0)
    seed_contract(store, "CON2", "ALUM", "SUP1", lead_time_days=2.0)
    seed_contract(store, "CON3", "ALUM", "SUP2", role="alternate")
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV2", "CON2", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    thin = chem_supply_shortage.shortage_risk(
        store, "NORTH", "ALUM", as_of=TODAY.isoformat(), window_days=10
    )
    assert (thin["cover_days"], thin["lead_time_days"], thin["dual_sourced"]) == (10.0, 2.0, True)
    assert (thin["risk_score"], thin["risk_band"]) == (10.0, "low")
    assert [(f["factor"], f["points"]) for f in thin["factors"]] == [("cover_below_14_days", 10.0)]


def test_risk_expiring_contract_and_mediocre_on_time(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    seed_chemical(store, "FERRIC", 1000.0)
    seed_contract(store, "CON1", "FERRIC", "SUP1", ends_on=SOON)
    seed_contract(store, "CON2", "FERRIC", "SUP2", role="alternate")
    for index in range(10):
        delivered = "2026-03-07" if index == 9 else "2026-03-04"
        chem_supply_deliveries.record_delivery(
            store,
            ACTOR,
            f"DLV{index}",
            "CON1",
            "2026-03-01",
            "2026-03-05",
            10.0,
            delivered_on=delivered,
        )
    dual = chem_supply_shortage.dual_sourcing_check(
        store, "NORTH", "FERRIC", as_of=TODAY.isoformat()
    )
    assert dual["dual_sourced"] is True
    assert dual["problems"] == ["contract_expiring_within_30_days"]
    risk = chem_supply_shortage.shortage_risk(
        store, "NORTH", "FERRIC", as_of=TODAY.isoformat(), window_days=10
    )
    assert (risk["cover_days"], risk["primary_on_time_pct"]) == (100.0, 90.0)
    assert (risk["risk_score"], risk["risk_band"]) == (17.0, "low")
    assert [(f["factor"], f["points"]) for f in risk["factors"]] == [
        ("contract_expiring", 10.0),
        ("mediocre_on_time", 7.0),
    ]


def seed_station(store: Store, code: str = "PS1") -> None:
    pump_energy.create_station(
        store, ACTOR, code, "NORTH", f"Station {code}", max_flow_m3h=1000.0, wet_well_max_m=3.0
    )


def test_station_and_duty_point_refusals(store: Store, plant: dict[str, object]) -> None:
    with raises_code("invalid_input"):
        pump_energy.create_station(
            store,
            ACTOR,
            "BAD1",
            "NORTH",
            "Bad",
            min_flow_m3h=100.0,
            max_flow_m3h=100.0,
            wet_well_max_m=3.0,
        )
    with raises_code("invalid_input"):
        pump_energy.create_station(
            store,
            ACTOR,
            "BAD2",
            "NORTH",
            "Bad",
            max_flow_m3h=100.0,
            wet_well_min_m=2.0,
            wet_well_max_m=2.0,
        )
    seed_station(store)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Pump 1", "pump")
    assets.create_asset(store, ACTOR, "PUMP2", "SOUTH", "Pump 2", "pump")
    assets.create_asset(store, ACTOR, "PUMP3", "NORTH", "Pump 3", "pump")
    with raises_code("invalid_input"):
        pump_energy.create_duty_point(
            store,
            ACTOR,
            "BAD3",
            "PS1",
            "PUMP1",
            "duty",
            400.0,
            20.0,
            40.0,
            min_speed_pct=80.0,
            max_speed_pct=70.0,
        )
    with raises_code("invalid_input"):
        pump_energy.create_duty_point(
            store, ACTOR, "BAD4", "PS1", "PUMP2", "duty", 400.0, 20.0, 40.0
        )
    duty = pump_energy.create_duty_point(
        store, ACTOR, "D1", "PS1", "PUMP1", "duty", 400.0, 20.0, 40.0
    )
    assert (duty["code"], duty["curve_points"], duty["plant_code"]) == ("D1", 0, "NORTH")
    with raises_code("duplicate"):
        pump_energy.create_duty_point(
            store, ACTOR, "D1", "PS1", "PUMP3", "assist", 400.0, 20.0, 40.0
        )
    with raises_code("not_found"):
        pump_energy.get_duty_point(store, "GHOST")
    pump_energy.set_station_status(store, ACTOR, "PS1", "retired")
    with raises_code("conflict"):
        pump_energy.create_duty_point(
            store, ACTOR, "D2", "PS1", "PUMP3", "assist", 400.0, 20.0, 40.0
        )
    with raises_code("conflict"):
        pump_tariffs.create_tariff_window(store, ACTOR, "LATE", "PS1", "Late", 6, 22, "0.20")


def test_tariff_selection_refusals_and_covering_window(
    store: Store, plant: dict[str, object]
) -> None:
    seed_station(store)
    seed_station(store, "PS2")
    seed_station(store, "PS3")
    day = pump_tariffs.create_tariff_window(store, ACTOR, "DAY", "PS1", "Day", 6, 22, "0.20")
    assert (day["price_per_kwh"], day["overnight"]) == ("0.2", False)
    pump_tariffs.create_tariff_window(store, ACTOR, "NIGHT", "PS2", "Night", 22, 6, "0.10")
    with raises_code("duplicate"):
        pump_tariffs.create_tariff_window(store, ACTOR, "DAY", "PS1", "Again", 6, 22, "0.20")
    with raises_code("invalid_input"):
        pump_tariffs.select_tariff(store, "PS1", "NIGHT", 23)
    with raises_code("conflict"):
        pump_tariffs.select_tariff(store, "PS1", "DAY", 23)
    chosen = pump_tariffs.select_tariff(store, "PS1", "DAY", 12)
    assert (chosen["code"], chosen["price_millicents_per_kwh"]) == ("DAY", 20000)
    with raises_code("conflict"):
        pump_tariffs.select_tariff(store, "PS3", None, 12)
    with raises_code("conflict"):
        pump_tariffs.select_tariff(store, "PS2", None, 12)
    cheapest = pump_tariffs.select_tariff(store, "PS2", None, 23)
    assert (cheapest["code"], cheapest["overnight"]) == ("NIGHT", True)


def test_efficiency_clamps_and_selection_power_limit() -> None:
    points = [
        {"flow_m3h": 100.0, "efficiency_pct": 60.0},
        {"flow_m3h": 300.0, "efficiency_pct": 80.0},
    ]
    assert pump_energy_curves.efficiency_at(points, 50.0) == 60.0
    assert pump_energy_curves.efficiency_at(points, 100.0) == 60.0
    assert pump_energy_curves.efficiency_at(points, 200.0) == 70.0
    assert pump_energy_curves.efficiency_at(points, 400.0) == 80.0
    duty = {
        "code": "D1",
        "asset_code": "PUMP1",
        "role": "duty",
        "rated_flow_m3h": 400.0,
        "rated_head_m": 20.0,
        "rated_power_kw": 40.0,
        "min_speed_pct": 50.0,
        "max_speed_pct": 100.0,
        "curve": [{"flow_m3h": 200.0, "efficiency_pct": 80.0}],
    }
    assert pump_energy_curves.evaluate_selection(({**duty, "curve": []},), 360.0, 10.0) is None
    assert (
        pump_energy_curves.evaluate_selection(({**duty, "rated_power_kw": 1.0},), 360.0, 10.0)
        is None
    )
    feasible = pump_energy_curves.evaluate_selection((duty,), 360.0, 10.0)
    assert feasible is not None
    assert feasible["codes"] == ("D1",)
    assert feasible["speed_pct"] == 90.0
    assert feasible["selections"] == [
        {
            "duty_code": "D1",
            "asset_code": "PUMP1",
            "role": "duty",
            "speed_pct": 90.0,
            "flow_m3h": 360.0,
            "power_kw": 12.262,
            "efficiency_pct": 80.0,
        }
    ]


def test_assessment_asset_scope_and_option_refusals(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    assets.create_asset(store, ACTOR, "SPUMP", "SOUTH", "South pump", "pump")
    assets.create_asset(store, ACTOR, "RPUMP", "NORTH", "Retired pump", "pump")
    assets.set_asset_status(store, ACTOR, "RPUMP", "retired")
    with raises_code("invalid_input"):
        resilience.create_assessment(
            store, ACTOR, "BAD1", "NORTH", "2026-01-10", 5, 4, asset_code="SPUMP"
        )
    with raises_code("conflict"):
        resilience.create_assessment(
            store, ACTOR, "BAD2", "NORTH", "2026-01-10", 5, 4, asset_code="RPUMP"
        )
    with raises_code("not_found"):
        resilience.get_assessment(store, "GHOST")
    resilience.create_assessment(store, ACTOR, "RA1", "NORTH", "2026-01-10", 5, 4)
    current = resilience.create_assessment(store, ACTOR, "RA2", "NORTH", "2026-06-10", 4, 4)
    assert (current["risk_score"], current["risk_band"]) == (16, "high")
    with raises_code("conflict"):
        resilience_options.create_option(
            store, ACTOR, "BAD3", "RA1", "Wall", "barrier", "10000", 50.0
        )
    with raises_code("invalid_input"):
        resilience_options.create_option(
            store, ACTOR, "BAD4", "RA2", "Wall", "barrier", "10000", 101.0
        )
    with raises_code("not_found"):
        resilience_options.get_option(store, "GHOST")
    priced = resilience_options.create_option(
        store, ACTOR, "OP1", "RA2", "Wall", "barrier", "10000", 50.0
    )
    assert (priced["residual_score"], priced["cost_cents_per_point"]) == (8.0, 125000)
    unpriced = resilience_options.create_option(
        store, ACTOR, "OP2", "RA2", "Study", "other", "5000", 0.0
    )
    assert (unpriced["residual_score"], unpriced["residual_band"]) == (16.0, "high")
    assert unpriced["cost_cents_per_point"] is None
    listed = resilience_options.list_options(store, "NORTH", "RA2", status="proposed")
    assert [(row["code"], row["cost_cents_per_point"]) for row in listed] == [
        ("OP1", 125000),
        ("OP2", None),
    ]
    assert [row["code"] for row in resilience_options.list_options(store, kind="other")] == ["OP2"]
    with raises_code("invalid_input"):
        resilience_options.set_option_status(
            store, ACTOR, "OP1", "approved", implemented_on="2026-09-01"
        )


def test_plan_listing_and_action_refusals(store: Store, plant: dict[str, object]) -> None:
    with raises_code("not_found"):
        resilience_plans.get_plan(store, "GHOST")
    plan = resilience_plans.create_plan(
        store, ACTOR, "PL1", "NORTH", "Climate plan", 2030, budget="80000"
    )
    assert (plan["budget"], plan["headroom_cents"], plan["completion_pct"]) == (
        "80000.00",
        8_000_000,
        None,
    )
    resilience_plans.create_plan(store, ACTOR, "PL2", "NORTH", "Later plan", 2035)
    assert [row["code"] for row in resilience_plans.list_plans(store, "NORTH", "draft")] == [
        "PL1",
        "PL2",
    ]
    assert resilience_plans.list_plans(store, status="active") == []
    action = resilience_plans.add_action(store, ACTOR, "AC1", "PL1", "Survey", 2, "2026-03-01")
    assert (action["cost_cents"], action["cost"], action["option_code"]) == (0, "0.00", None)
    assert resilience_plans.get_action(store, "AC1", as_of="2026-06-01")["overdue"] is True
    with raises_code("not_found"):
        resilience_plans.get_action(store, "GHOST")
    with raises_code("conflict"):
        resilience_plans.set_action_status(store, ACTOR, "AC1", "done")
    with raises_code("conflict"):
        resilience_plans.set_action_status(
            store, ACTOR, "AC1", "in_progress", completed_on="2026-06-02"
        )
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    resilience.create_assessment(store, ACTOR, "RAS", "SOUTH", "2026-01-10", 3, 3)
    resilience_options.create_option(store, ACTOR, "OPS", "RAS", "Wall", "barrier", "10000", 50.0)
    with raises_code("conflict"):
        resilience_plans.add_action(
            store, ACTOR, "AC2", "PL1", "Wall", 1, "2027-01-01", option_code="OPS"
        )
    resilience.create_assessment(store, ACTOR, "RAN", "NORTH", "2026-01-10", 3, 3)
    resilience_options.create_option(store, ACTOR, "OPR", "RAN", "Wall", "barrier", "10000", 50.0)
    resilience_options.set_option_status(store, ACTOR, "OPR", "rejected")
    with raises_code("conflict"):
        resilience_plans.add_action(
            store, ACTOR, "AC3", "PL1", "Wall", 1, "2027-01-01", option_code="OPR"
        )
    resilience_plans.set_plan_status(store, ACTOR, "PL2", "active")
    done_plan = resilience_plans.set_plan_status(store, ACTOR, "PL2", "completed")
    assert done_plan["status"] == "completed"
    with raises_code("conflict"):
        resilience_plans.add_action(store, ACTOR, "AC4", "PL2", "Late", 1, "2027-01-01")
