"""Valorisation edge branches: acceptance problems and refusals."""

from __future__ import annotations

import pytest

from settlepoint import grit, plants, valorisation, valorisation_batches
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_valorisation import _batch, _outlet


def test_route_problems_all_named() -> None:
    batch = {
        "plant_code": "SOUTH",
        "status": "quarantined",
        "material": "screenings",
        "organic_pct": 10.0,
        "contamination_pct": 20.0,
        "moisture_pct": 90.0,
    }
    outlet = {
        "plant_code": "NORTH",
        "status": "suspended",
        "route": "aggregate_reuse",
        "max_organic_pct": 5.0,
        "max_contamination_pct": 2.0,
        "max_moisture_pct": 30.0,
    }
    assert valorisation.route_problems(batch, outlet) == [
        "plant_mismatch",
        "outlet_not_active",
        "batch_not_stored",
        "material_not_accepted_on_route",
        "organic_above_route_limit",
        "contamination_above_route_limit",
        "moisture_above_route_limit",
        "organic_above_outlet_limit",
        "contamination_above_outlet_limit",
        "moisture_above_outlet_limit",
        "reject_grade",
    ]
    compost = {**outlet, "route": "compost_feedstock", "status": "active", "max_organic_pct": 100.0}
    low = {
        **batch,
        "plant_code": "NORTH",
        "status": "stored",
        "contamination_pct": 1.0,
        "moisture_pct": 10.0,
    }
    assert valorisation.route_problems(low, compost) == ["organic_below_route_minimum"]
    with pytest.raises(DomainError):
        valorisation.require_pct(101.0, "organic_pct")


def test_valorisation_edges(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        valorisation.create_outlet(
            store,
            ACTOR,
            "BAD",
            "NORTH",
            "Bad",
            "landfill",
            outlet_monthly_capacity_tonnes=10.0,
            outlet_contract_start="2026-12-31",
            outlet_contract_end="2026-01-01",
        )
    _outlet(store)
    grit.create_unit(store, ACTOR, "GU1", "NORTH", "Washer", "washer", 1000.0)
    batch = valorisation_batches.create_batch(
        store,
        ACTOR,
        "B1",
        "NORTH",
        "washed_grit",
        "2026-03-01",
        100.0,
        70.0,
        20.0,
        10.0,
        2.0,
        0.5,
        batch_grit_unit_code="GU1",
    )
    assert batch["grit_unit_code"] == "GU1"
    with pytest.raises(DomainError):
        _batch(store, "B1")
    valorisation_batches.set_batch_status(store, ACTOR, "B1", "quarantined")
    with pytest.raises(DomainError):
        valorisation_batches.record_dispatch(store, ACTOR, "D1", "B1", "AGG", "2026-03-05", 1.0)
    valorisation_batches.set_batch_status(store, ACTOR, "B1", "stored")
    valorisation_batches.record_dispatch(store, ACTOR, "D1", "B1", "AGG", "2026-03-05", 60.0)
    for code, batch_code, day, tonnes in (
        ("D1", "B1", "2026-03-06", 1.0),
        ("D2", "B1", "2026-03-06", 50.0),
        ("D3", "B1", "2027-01-05", 1.0),
        ("D4", "B1", "2025-12-05", 1.0),
    ):
        with pytest.raises(DomainError):
            valorisation_batches.record_dispatch(store, ACTOR, code, batch_code, "AGG", day, tonnes)
    valorisation_batches.record_dispatch(store, ACTOR, "D5", "B1", "AGG", "2026-03-07", 10.0)
    _batch(store, "B3")
    with pytest.raises(DomainError):
        valorisation_batches.record_dispatch(store, ACTOR, "D6", "B3", "AGG", "2026-03-08", 40.0)
    valorisation_batches.create_batch(
        store, ACTOR, "B0", "NORTH", "washed_grit", "2025-12-01", 10.0, 5.0, 1.0, 10.0, 2.0, 0.5
    )
    with pytest.raises(DomainError):
        valorisation_batches.record_dispatch(store, ACTOR, "D7", "B0", "AGG", "2025-12-05", 1.0)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    with pytest.raises(DomainError):
        valorisation_batches.create_batch(
            store,
            ACTOR,
            "B2",
            "SOUTH",
            "washed_grit",
            "2026-03-01",
            10.0,
            5.0,
            1.0,
            10.0,
            2.0,
            0.5,
            batch_grit_unit_code="GU1",
        )
