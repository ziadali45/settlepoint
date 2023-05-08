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


def test_manifest_delivery_variance(store: Store, plant: dict[str, object]) -> None:
    _batch(store)
    manifests.create_manifest(store, ACTOR, "MAN1", "SB1", "Haul Co", "Landfill")
    with pytest.raises(DomainError) as exc:
        manifests.transition_manifest(store, ACTOR, "MAN1", "delivered", received_wet_tonnes=39.0)
    assert exc.value.code == "invalid_transition"
    manifests.transition_manifest(store, ACTOR, "MAN1", "in_transit", at="2026-03-02T08:00:00Z")
    with pytest.raises(DomainError):
        manifests.transition_manifest(store, ACTOR, "MAN1", "delivered", at="2026-03-02T12:00:00Z")
    done = manifests.transition_manifest(
        store, ACTOR, "MAN1", "delivered", at="2026-03-02T12:00:00Z", received_wet_tonnes=38.0
    )
    assert done["variance_wet_tonnes"] == -2.0
    assert done["variance_pct"] == -5.0
    summary = manifests.manifest_summary(store, "NORTH")
    assert summary["manifests"] == 1
    assert summary["open_manifests"] == 0
    assert summary["delivered_variance_pct"] == -5.0
