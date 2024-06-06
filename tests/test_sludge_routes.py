"""Sludge outlets, quoting, weekly plans, delivery and variance."""

from __future__ import annotations

import pytest

from settlepoint import sludge, sludge_routes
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
