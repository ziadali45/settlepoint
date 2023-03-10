"""Catchments: creation rules, listing, and status transitions."""

from __future__ import annotations

import pytest

from settlepoint import network, network_assets, plants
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


@pytest.fixture()
def catchment(store: Store, plant: dict[str, object]) -> dict[str, object]:
    return network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)


def test_create_and_get_manhole(store: Store, catchment: dict[str, object]) -> None:
    created = network_assets.create_manhole(
        store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2, location="High Street junction"
    )
    assert created["status"] == "operational"
    assert created["computed_depth_m"] == 3.2
    assert created["incoming_pipes"] == 0
    assert created["outgoing_pipes"] == 0
    assert network.get_catchment(store, "NE")["manholes"] == 1


def test_manhole_level_validation(store: Store, catchment: dict[str, object]) -> None:
    # Cover below invert.
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.0, 49.0, 52.0)
    assert excinfo.value.code == "invalid_input"
    # Recorded depth disagrees with the levels by more than tolerance.
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 1.0, 52.4, 49.2)
    assert "depth_m" in excinfo.value.message
    # Within tolerance is accepted.
    ok = network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.0, 52.4, 49.2)
    assert ok["depth_m"] == 3.0
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH2", "GHOST", 3.2, 52.4, 49.2)
    assert excinfo.value.code == "not_found"


def test_manhole_list_and_status(store: Store, catchment: dict[str, object]) -> None:
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 2.8, 51.0, 48.2)
    network_assets.set_manhole_status(store, ACTOR, "MH2", "blocked")
    assert [row["code"] for row in network_assets.list_manholes(store, "NE")] == ["MH1", "MH2"]
    blocked = network_assets.list_manholes(store, status="blocked")
    assert [row["code"] for row in blocked] == ["MH2"]
    assert network_assets.set_manhole_status(store, ACTOR, "MH2", "operational")
    network_assets.set_manhole_status(store, ACTOR, "MH1", "sealed")
    with pytest.raises(DomainError) as excinfo:
        network_assets.set_manhole_status(store, ACTOR, "MH1", "blocked")
    assert excinfo.value.code == "invalid_transition"
