"""Sludge outlets, quoting, weekly plans, delivery and variance."""

from __future__ import annotations

import pytest

from settlepoint import plants, sludge, sludge_route_delivery, sludge_route_plans, sludge_routes
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def add_outlet(
    store: Store,
    code: str,
    *,
    route: str = "land_application",
    distance_km: float = 10.0,
    capacity: float = 30.0,
    gate: int = 4000,
    haul: int = 50,
    low: float = 15.0,
    high: float = 40.0,
) -> dict[str, object]:
    return sludge_routes.create_outlet(
        store,
        ACTOR,
        code,
        "NORTH",
        f"{code} site",
        route,
        distance_km,
        capacity,
        gate,
        haul,
        low,
        high,
    )


def add_batch(
    store: Store, code: str, wet: float = 40.0, ds: float = 25.0, status: str = "dewatered"
) -> dict[str, object]:
    sludge.create_sludge_batch(store, ACTOR, code, "NORTH", "2026-03-02", wet, ds)
    if status != "stored":
        sludge.transition_sludge_batch(store, ACTOR, code, status)
    return sludge.get_sludge_batch(store, code)


def seed_outlets(store: Store) -> None:
    add_outlet(store, "LAND")
    add_outlet(store, "COMP", route="composting", distance_km=40.0, capacity=100.0, gate=3000)
    add_outlet(
        store,
        "INCIN",
        route="incineration",
        distance_km=5.0,
        capacity=100.0,
        gate=9000,
        low=30.0,
        high=60.0,
    )


def test_outlet_creation_validation_and_listing(store: Store, plant: dict[str, object]) -> None:
    outlet = add_outlet(store, "LAND")
    assert outlet["unit_cost_cents_per_wet_tonne"] == 4500
    assert outlet["status"] == "active"
    with pytest.raises(DomainError) as dup:
        add_outlet(store, "LAND")
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError):
        add_outlet(store, "BAD", low=41.0, high=40.0)
    with pytest.raises(DomainError):
        add_outlet(store, "BAD2", gate=-1)
    with pytest.raises(DomainError):
        sludge_routes.create_outlet(
            store, None, "X1", "NORTH", "x", "landfill", 1.0, 1.0, 1, 1, 1.0, 2.0
        )
    add_outlet(store, "COMP", route="composting")
    assert [row["code"] for row in sludge_routes.list_outlets(store, "NORTH")] == ["COMP", "LAND"]
    assert [row["code"] for row in sludge_routes.list_outlets(store, route="composting")] == [
        "COMP"
    ]
    suspended = sludge_routes.set_outlet_status(store, ACTOR, "COMP", "suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(DomainError) as bad:
        sludge_routes.set_outlet_status(store, ACTOR, "COMP", "suspended")
    assert bad.value.code == "invalid_transition"


def test_price_rounds_half_cents_up_exactly() -> None:
    # 1.005 t at 100 cents is exactly 100.5 cents; binary float
    # multiplication lands just below the half and would bill 100.
    outlet = {"gate_fee_cents_per_wet_tonne": 100, "haul_cents_per_tonne_km": 0, "distance_km": 0.0}
    priced = sludge_routes.price(outlet, 1.005, 25.0)
    assert priced["cost_cents"] == 101
    assert priced["gate_cents"] == 101
    assert priced["haul_cents"] == 0


def test_quote_prices_gate_haul_and_carbon(store: Store, plant: dict[str, object]) -> None:
    seed_outlets(store)
    add_batch(store, "B1")
    quote = sludge_routes.quote_route(store, "B1", "LAND")
    assert quote["feasible"] is True
    assert quote["dry_tonnes"] == 10.0
    assert quote["gate_cents"] == 160000
    assert quote["haul_cents"] == 20000
    assert quote["cost_cents"] == 180000
    assert quote["cost_per_dry_tonne_cents"] == 18000
    assert quote["co2_kg"] == 36.0
    assert quote["co2_kg_per_dry_tonne"] == 3.6
    part = sludge_routes.quote_route(store, "B1", "COMP", wet_tonnes=10.0)
    assert part["cost_cents"] == 50000
    assert part["co2_kg"] == 36.0
    with pytest.raises(DomainError):
        sludge_routes.quote_route(store, "B1", "LAND", wet_tonnes=41.0)


def test_quote_names_every_infeasibility(store: Store, plant: dict[str, object]) -> None:
    seed_outlets(store)
    add_batch(store, "WET", ds=10.0)
    quote = sludge_routes.quote_route(store, "WET", "INCIN")
    assert quote["feasible"] is False
    assert quote["reasons"] == ["cake_too_wet"]
    assert quote["partial"] is True
    add_batch(store, "STORED1", status="stored")
    stored = sludge_routes.quote_route(store, "STORED1", "LAND")
    assert stored["reasons"] == ["batch_stored"]
    sludge_routes.set_outlet_status(store, ACTOR, "LAND", "suspended")
    add_batch(store, "B2")
    assert sludge_routes.quote_route(store, "B2", "LAND")["reasons"] == ["outlet_suspended"]


def test_alternatives_rank_cheapest_feasible_first(store: Store, plant: dict[str, object]) -> None:
    seed_outlets(store)
    add_batch(store, "B1")
    result = sludge_routes.route_alternatives(store, "B1")
    assert [row["outlet_code"] for row in result["options"]] == ["LAND", "COMP", "INCIN"]
    assert result["cheapest_outlet"] == "LAND"
    assert result["options"][0]["cost_cents"] == 180000
    assert result["options"][1]["cost_cents"] == 200000
    assert result["options"][2]["feasible"] is False
    assert result["partial"] is False
    add_batch(store, "SOUP", ds=5.0)
    none = sludge_routes.route_alternatives(store, "SOUP")
    assert none["cheapest_outlet"] is None
    assert none["partial"] is True


def built_plan(store: Store) -> dict[str, object]:
    seed_outlets(store)
    add_batch(store, "B1")
    add_batch(store, "B2", wet=20.0)
    sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", "2026-03-09")
    return sludge_route_plans.build_plan(store, ACTOR, "WK10")


def test_build_splits_batches_at_capacity_cheapest_first(
    store: Store, plant: dict[str, object]
) -> None:
    built = built_plan(store)
    rows = built["allocation_rows"]
    assert [(row["batch_code"], row["outlet_code"], row["wet_tonnes"]) for row in rows] == [
        ("B1", "COMP", 10.0),
        ("B2", "COMP", 20.0),
        ("B1", "LAND", 30.0),
    ]
    assert built["planned_wet_tonnes"] == 60.0
    assert built["planned_dry_tonnes"] == 15.0
    assert built["planned_cost_cents"] == 285000
    assert built["planned_co2_kg"] == 135.0
    assert built["cost_per_dry_tonne_cents"] == 19000
    assert built["unassigned"] == []
    assert built["partial"] is False
    assert rows[0]["scheduled_on"] == "2026-03-09"
    with pytest.raises(DomainError) as again:
        sludge_route_plans.build_plan(store, ACTOR, "WK10")
    assert again.value.code == "conflict"


def test_build_reports_unassigned_and_honours_other_plans(
    store: Store, plant: dict[str, object]
) -> None:
    seed_outlets(store)
    add_batch(store, "BIG", wet=200.0)
    add_batch(store, "SOUP", wet=10.0, ds=5.0)
    sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", "2026-03-09")
    built = sludge_route_plans.build_plan(store, ACTOR, "WK10", ["BIG", "SOUP"])
    assert built["planned_wet_tonnes"] == 130.0
    unassigned = {row["batch_code"]: row for row in built["unassigned"]}
    assert unassigned["BIG"]["wet_tonnes"] == 70.0
    assert unassigned["BIG"]["reasons"] == ["capacity_exhausted"]
    assert unassigned["SOUP"]["reasons"] == ["cake_too_wet"]
    assert built["partial"] is True
    sludge_route_plans.create_plan(store, ACTOR, "WK10B", "NORTH", "2026-03-09")
    second = sludge_route_plans.build_plan(store, ACTOR, "WK10B", ["BIG"])
    assert second["planned_wet_tonnes"] == 0
    assert second["unassigned"][0]["reasons"] == ["already_planned"]


def test_plan_week_must_start_on_monday(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        sludge_route_plans.create_plan(store, ACTOR, "WKX", "NORTH", "2026-03-10")
    sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", "2026-03-09")
    with pytest.raises(DomainError) as empty:
        sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "confirmed")
    assert empty.value.code == "conflict"
    with pytest.raises(DomainError):
        sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "completed")
    cancelled = sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "cancelled")
    assert cancelled["status"] == "cancelled"


def test_delivery_completes_plan_and_variance_is_exact(
    store: Store, plant: dict[str, object]
) -> None:
    built = built_plan(store)
    rows = built["allocation_rows"]
    land = next(row for row in rows if row["outlet_code"] == "LAND")
    with pytest.raises(DomainError):
        sludge_route_delivery.record_actual(store, ACTOR, land["code"], 29.0, 130500, "2026-03-09")
    sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "confirmed")
    first = sludge_route_delivery.record_actual(
        store, ACTOR, land["code"], 29.0, 130500, "2026-03-09"
    )
    assert first["plan_status"] == "confirmed"
    with pytest.raises(DomainError):
        sludge_route_delivery.record_actual(store, ACTOR, land["code"], 29.0, 1, "2026-03-09")
    with pytest.raises(DomainError):
        sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "cancelled")
    variance = sludge_route_delivery.plan_variance(store, "WK10")
    assert variance["delivered"] == 1
    assert variance["outstanding"] == 2
    assert variance["cost_variance_cents"] == -4500
    assert variance["cost_variance_pct"] == -3.3
    assert variance["partial"] is True
    sludge_route_delivery.record_actual(store, ACTOR, rows[0]["code"], 10.0, 51000, "2026-03-10")
    last = sludge_route_delivery.record_actual(
        store, ACTOR, rows[1]["code"], 20.5, 102500, "2026-03-11"
    )
    assert last["plan_status"] == "completed"
    done = sludge_route_delivery.plan_variance(store, "WK10")
    assert done["actual_wet_tonnes"] == 59.5
    assert done["actual_cost_cents"] == 284000
    assert done["partial"] is False


def test_schedule_and_utilisation(store: Store, plant: dict[str, object]) -> None:
    built_plan(store)
    add_batch(store, "LATE", wet=5.0)
    schedule = sludge_route_delivery.weekly_schedule(store, "NORTH", "2026-03-09")
    assert schedule["planned_wet_tonnes"] == 60.0
    assert [row["batch_code"] for row in schedule["unplanned_batches"]] == ["LATE"]
    assert schedule["partial"] is True
    assert schedule["days"][0]["date"] == "2026-03-09"
    assert schedule["days"][0]["loads"] == 3
    utilisation = sludge_route_delivery.outlet_utilisation(store, "NORTH", "2026-03-09")
    by_code = {row["outlet_code"]: row for row in utilisation["outlets"]}
    assert by_code["LAND"]["utilisation_pct"] == 100.0
    assert by_code["LAND"]["remaining_wet_tonnes"] == 0.0
    assert by_code["COMP"]["allocated_wet_tonnes"] == 30.0
    assert by_code["COMP"]["utilisation_pct"] == 30.0
    assert by_code["INCIN"]["loads"] == 0
    assert utilisation["partial"] is False


def test_refusal_branches(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 20000.0)
    with pytest.raises(DomainError):
        add_outlet(store, "NEG", haul=-1)
    seed_outlets(store)
    add_batch(store, "DRY", ds=50.0)
    assert sludge_routes.quote_route(store, "DRY", "LAND")["reasons"] == ["cake_too_dry"]
    sludge_routes.create_outlet(
        store, ACTOR, "SOUTH1", "SOUTH", "South site", "landfill", 5.0, 50.0, 1000, 10, 10.0, 40.0
    )
    add_batch(store, "B1")
    assert sludge_routes.quote_route(store, "B1", "SOUTH1")["reasons"] == ["different_plant"]
    with pytest.raises(DomainError):
        sludge_route_plans.create_plan(store, ACTOR, "X" * 59, "NORTH", "2026-03-09")
    sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", "2026-03-09")
    with pytest.raises(DomainError) as dup:
        sludge_route_plans.create_plan(store, ACTOR, "WK10", "NORTH", "2026-03-09")
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError):
        sludge_route_plans.build_plan(store, ACTOR, "WK10", ["B1", "B1"])
    sludge.create_sludge_batch(store, ACTOR, "SB1", "SOUTH", "2026-03-02", 10.0, 25.0)
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "dewatered")
    built = sludge_route_plans.build_plan(store, ACTOR, "WK10", ["SB1", "B1"])
    assert built["unassigned"][0]["reasons"] == ["different_plant"]
    sludge_route_delivery.transition_plan(store, ACTOR, "WK10", "confirmed")
    with pytest.raises(DomainError) as booked:
        sludge_routes.set_outlet_status(store, ACTOR, "LAND", "closed")
    assert booked.value.code == "conflict"
    row = built["allocation_rows"][0]
    with pytest.raises(DomainError):
        sludge_route_delivery.record_actual(store, ACTOR, row["code"], 1.0, -1, "2026-03-09")
    with pytest.raises(DomainError):
        sludge_route_delivery.record_actual(store, ACTOR, row["code"], 1.0, 100, "2026-04-01")
    with pytest.raises(DomainError):
        sludge_route_delivery.weekly_schedule(store, "NORTH", "2026-03-10")
    sludge_route_plans.create_plan(store, ACTOR, "WK11", "NORTH", "2026-03-16")
    sludge_route_delivery.transition_plan(store, ACTOR, "WK11", "cancelled")
    with pytest.raises(DomainError):
        sludge_route_plans.build_plan(store, ACTOR, "WK11")
