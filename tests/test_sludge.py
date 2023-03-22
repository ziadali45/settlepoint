"""Sludge batches: dry-tonnes arithmetic and validation."""

from __future__ import annotations

import pytest

from settlepoint import plants, sludge
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_create_batch_computes_dry_tonnes(store: Store, plant: dict[str, object]) -> None:
    batch = sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 22.5)
    assert batch["status"] == "stored"
    assert batch["dry_tonnes"] == 9.0
    assert sludge.get_sludge_batch(store, "SB1")["wet_tonnes"] == 40.0


def test_batch_validation(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 0.0, 20.0)
    with pytest.raises(DomainError):
        sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 101.0)
    with pytest.raises(DomainError) as excinfo:
        sludge.create_sludge_batch(store, ACTOR, "SB1", "GHOST", "2026-03-01", 40.0, 20.0)
    assert excinfo.value.code == "not_found"
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 20.0)
    with pytest.raises(DomainError) as excinfo:
        sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-02", 10.0, 20.0)
    assert excinfo.value.code == "duplicate"


def test_batch_unit_must_belong_to_plant(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 9000.0)
    plants.create_unit(store, ACTOR, "DIG1", "SOUTH", "Digester", "digester", 5000.0)
    with pytest.raises(DomainError) as excinfo:
        sludge.create_sludge_batch(
            store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 20.0, unit_code="DIG1"
        )
    assert excinfo.value.code == "invalid_input"
    plants.create_unit(store, ACTOR, "DIG2", "NORTH", "Digester", "digester", 5000.0)
    batch = sludge.create_sludge_batch(
        store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 20.0, unit_code="DIG2"
    )
    assert batch["unit_code"] == "DIG2"


def test_list_batches_filters(store: Store, plant: dict[str, object]) -> None:
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 20.0)
    sludge.create_sludge_batch(store, ACTOR, "SB2", "NORTH", "2026-03-05", 30.0, 25.0)
    assert [row["code"] for row in sludge.list_sludge_batches(store, "NORTH")] == ["SB2", "SB1"]
    assert sludge.list_sludge_batches(store, status="disposed") == []
    with pytest.raises(DomainError):
        sludge.list_sludge_batches(store, status="composted")


def test_sludge_lifecycle_and_disposal_rules(store: Store, plant: dict[str, object]) -> None:
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
    assert sludge.transition_sludge_batch(store, ACTOR, "SB1", "digesting")["status"] == "digesting"
    with pytest.raises(DomainError) as excinfo:
        sludge.transition_sludge_batch(
            store, ACTOR, "SB1", "disposed", disposal_route="landfill", disposed_on="2026-03-10"
        )
    assert excinfo.value.code == "invalid_transition"
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "digested")
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "dewatered")
    with pytest.raises(DomainError) as excinfo:
        sludge.transition_sludge_batch(store, ACTOR, "SB1", "disposed")
    assert excinfo.value.code == "invalid_input"
    disposed = sludge.transition_sludge_batch(
        store,
        ACTOR,
        "SB1",
        "disposed",
        disposal_route="land_application",
        disposed_on="2026-03-20",
        contractor="AgriSpread",
        cost_cents=45000,
    )
    assert disposed["disposal_route"] == "land_application"
    assert disposed["contractor"] == "AgriSpread"
    assert disposed["dry_tonnes"] == 10.0
    with pytest.raises(DomainError):
        sludge.transition_sludge_batch(store, ACTOR, "SB1", "stored")


def test_sludge_summary(store: Store, plant: dict[str, object]) -> None:
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
    sludge.transition_sludge_batch(
        store,
        ACTOR,
        "SB1",
        "disposed",
        disposal_route="landfill",
        disposed_on="2026-03-10",
        cost_cents=30000,
    )
    sludge.create_sludge_batch(store, ACTOR, "SB2", "NORTH", "2026-03-05", 20.0, 20.0)
    summary = sludge.sludge_summary(store, "NORTH")
    assert summary["batches"] == 2
    assert summary["wet_tonnes"] == 60.0
    assert summary["dry_tonnes"] == 14.0
    assert summary["disposed_dry_tonnes"] == 10.0
    assert summary["disposal_cost_cents"] == 30000
    assert summary["cost_per_dry_tonne_cents"] == 3000
    assert summary["open_batches"] == 1
    assert summary["by_route"][0]["disposal_route"] == "landfill"
    march = sludge.sludge_summary(store, "NORTH", since="2026-03-02", until="2026-03-31")
    assert march["batches"] == 1
