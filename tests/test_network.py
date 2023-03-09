"""Catchments: creation rules, listing, and status transitions."""

from __future__ import annotations

import pytest

from settlepoint import network, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_create_and_get_catchment(store: Store, plant: dict[str, object]) -> None:
    created = network.create_catchment(
        store, ACTOR, "north-east", "NORTH", "North East", 125.5, 42000
    )
    assert created["code"] == "NORTH-EAST"
    assert created["plant_code"] == "NORTH"
    assert created["status"] == "active"
    assert created["manholes"] == 0
    assert created["pipe_segments"] == 0
    assert created["in_service_length_m"] == 0
    assert network.get_catchment(store, "NORTH-EAST")["area_ha"] == 125.5


def test_catchment_validation(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "GHOST", "Nowhere", 10.0)
    assert excinfo.value.code == "not_found"
    with pytest.raises(DomainError):
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Zero area", 0.0)
    with pytest.raises(DomainError):
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Negative pop", 10.0, -1)
    network.create_catchment(store, ACTOR, "C1", "NORTH", "One", 10.0)
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Again", 10.0)
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError) as excinfo:
        network.get_catchment(store, "GHOST")
    assert excinfo.value.code == "not_found"


def test_catchment_on_decommissioned_plant_refused(store: Store, plant: dict[str, object]) -> None:
    plants.set_plant_status(store, ACTOR, "NORTH", "decommissioned")
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Late", 10.0)
    assert excinfo.value.code == "conflict"


def test_list_catchments_filters(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 9000.0)
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)
    network.create_catchment(store, ACTOR, "NW", "NORTH", "North West", 80.0, 500)
    network.create_catchment(store, ACTOR, "SE", "SOUTH", "South East", 60.0, 250)
    network.set_catchment_status(store, ACTOR, "NW", "offline")
    assert [row["code"] for row in network.list_catchments(store)] == ["NE", "NW", "SE"]
    assert [row["code"] for row in network.list_catchments(store, "NORTH")] == ["NE", "NW"]
    assert [row["code"] for row in network.list_catchments(store, status="offline")] == ["NW"]
    with pytest.raises(DomainError):
        network.list_catchments(store, status="flooded")


def test_catchment_status_transitions(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0)
    assert network.set_catchment_status(store, ACTOR, "NE", "offline")["status"] == "offline"
    assert network.set_catchment_status(store, ACTOR, "NE", "active")["status"] == "active"
    network.set_catchment_status(store, ACTOR, "NE", "decommissioned")
    with pytest.raises(DomainError) as excinfo:
        network.set_catchment_status(store, ACTOR, "NE", "active")
    assert excinfo.value.code == "invalid_transition"
