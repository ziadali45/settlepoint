"""Plants and process units: lifecycle, transitions, capacity."""

from __future__ import annotations

import pytest

from settlepoint import plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_create_and_get_plant(store: Store) -> None:
    plant = plants.create_plant(store, ACTOR, "north", "North Works", 42000.0)
    assert plant["code"] == "NORTH"
    assert plant["status"] == "active"
    assert plants.get_plant(store, "NORTH")["design_flow_m3d"] == 42000.0


def test_duplicate_plant_rejected(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as exc:
        plants.create_plant(store, ACTOR, "NORTH", "Again", 100.0)
    assert exc.value.code == "duplicate"


def test_plant_requires_actor_and_positive_flow(store: Store) -> None:
    with pytest.raises(DomainError) as exc:
        plants.create_plant(store, None, "NORTH", "North", 100.0)
    assert exc.value.code == "actor_required"
    with pytest.raises(DomainError):
        plants.create_plant(store, ACTOR, "NORTH", "North", 0.0)


def test_missing_plant_is_not_found(store: Store) -> None:
    with pytest.raises(DomainError) as exc:
        plants.get_plant(store, "GHOST")
    assert exc.value.code == "not_found"


def test_plant_status_transitions(store: Store, plant: dict[str, object]) -> None:
    assert plants.set_plant_status(store, ACTOR, "NORTH", "offline")["status"] == "offline"
    assert plants.set_plant_status(store, ACTOR, "NORTH", "active")["status"] == "active"
    plants.set_plant_status(store, ACTOR, "NORTH", "decommissioned")
    with pytest.raises(DomainError) as exc:
        plants.set_plant_status(store, ACTOR, "NORTH", "active")
    assert exc.value.code == "invalid_transition"


def test_list_plants_filters_by_status(store: Store) -> None:
    plants.create_plant(store, ACTOR, "AAA", "A", 100.0)
    plants.create_plant(store, ACTOR, "BBB", "B", 200.0)
    plants.set_plant_status(store, ACTOR, "BBB", "offline")
    assert [p["code"] for p in plants.list_plants(store, "offline")] == ["BBB"]
    assert len(plants.list_plants(store)) == 2


def test_units_and_capacity_bottleneck(store: Store, plant: dict[str, object]) -> None:
    plants.create_unit(store, ACTOR, "SCR1", "NORTH", "Screens", "screening", 50000.0)
    plants.create_unit(store, ACTOR, "AER1", "NORTH", "Aeration", "aeration_basin", 30000.0)
    plants.create_unit(store, ACTOR, "UV1", "NORTH", "UV", "disinfection", 45000.0)
    plants.set_unit_status(store, ACTOR, "UV1", "maintenance")
    capacity = plants.plant_capacity(store, "NORTH")
    assert capacity["units"] == 3
    assert capacity["in_service_capacity_m3d"] == 80000.0
    assert capacity["bottleneck_m3d"] == 30000.0
    assert capacity["headroom_pct"] == round(100.0 * 30000.0 / 42000.0, 2)


def test_unit_requires_known_plant_and_kind(
    store: Store, plant: dict[str, object]
) -> None:
    with pytest.raises(DomainError) as exc:
        plants.create_unit(store, ACTOR, "X1", "GHOST", "X", "screening", 10.0)
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError):
        plants.create_unit(store, ACTOR, "X1", "NORTH", "X", "warp_drive", 10.0)


def test_mutations_are_audited(store: Store, plant: dict[str, object]) -> None:
    rows = store.query_all("SELECT * FROM audit_log WHERE entity = 'plant'")
    assert len(rows) == 1
    assert rows[0]["actor"] == ACTOR
    assert rows[0]["action"] == "create"
