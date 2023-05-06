"""Sludge transfer manifests: dispatch, delivery, weight variance."""

from __future__ import annotations

import pytest

from settlepoint import manifests, sludge
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _batch(store: Store, code: str = "SB1") -> None:
    sludge.create_sludge_batch(store, ACTOR, code, "NORTH", "2026-03-01", 40.0, 25.0)


def test_create_manifest_rules(store: Store, plant: dict[str, object]) -> None:
    _batch(store)
    manifest = manifests.create_manifest(
        store, ACTOR, "MAN1", "SB1", "Haul Co", "Landfill Site", vehicle="TRUCK-7"
    )
    assert manifest["status"] == "prepared"
    assert manifest["dispatched_wet_tonnes"] == 40.0
    assert manifest["variance_pct"] is None
    with pytest.raises(DomainError) as exc:
        manifests.create_manifest(store, ACTOR, "MAN2", "SB1", "Haul Co", "Elsewhere")
    assert exc.value.code == "conflict"
    rows = manifests.list_manifests(store, batch_code="SB1", status="prepared")
    assert [row["code"] for row in rows] == ["MAN1"]


def test_manifest_refuses_undispatchable_batch(store: Store, plant: dict[str, object]) -> None:
    _batch(store)
    sludge.transition_sludge_batch(store, ACTOR, "SB1", "digesting")
    with pytest.raises(DomainError) as exc:
        manifests.create_manifest(store, ACTOR, "MAN1", "SB1", "Haul Co", "Landfill")
    assert exc.value.code == "invalid_transition"
