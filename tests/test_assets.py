"""Assets: registration, status lifecycle, service scheduling."""

from __future__ import annotations

import pytest

from settlepoint import assets, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _pump(store: Store, code: str = "PMP1", **kwargs: object) -> dict[str, object]:
    return assets.create_asset(
        store,
        ACTOR,
        code,
        "NORTH",
        "Return pump",
        "pump",
        **kwargs,  # type: ignore[arg-type]
    )


def test_create_asset_defaults(store: Store, plant: dict[str, object]) -> None:
    asset = _pump(store)
    assert asset["status"] == "operational"
    assert asset["criticality"] == "medium"
    assert asset["unit_code"] is None


def test_asset_unit_must_belong_to_plant(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South", 1000.0)
    plants.create_unit(store, ACTOR, "SCR9", "SOUTH", "Screens", "screening", 900.0)
    with pytest.raises(DomainError) as exc:
        _pump(store, unit_code="SCR9")
    assert exc.value.code == "invalid_input"


def test_service_before_install_rejected(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        _pump(store, installed_on="2026-06-01", next_service_on="2026-01-01")


def test_asset_status_lifecycle(store: Store, plant: dict[str, object]) -> None:
    _pump(store)
    assert assets.set_asset_status(store, ACTOR, "PMP1", "failed")["status"] == "failed"
    assert assets.set_asset_status(store, ACTOR, "PMP1", "operational")["status"] == ("operational")
    assets.set_asset_status(store, ACTOR, "PMP1", "retired")
    with pytest.raises(DomainError) as exc:
        assets.set_asset_status(store, ACTOR, "PMP1", "operational")
    assert exc.value.code == "invalid_transition"


def test_record_service_revives_failed_and_reschedules(
    store: Store, plant: dict[str, object]
) -> None:
    _pump(store, next_service_on="2026-01-01")
    assets.set_asset_status(store, ACTOR, "PMP1", "failed")
    serviced = assets.record_service(store, ACTOR, "PMP1", "2026-07-01")
    assert serviced["status"] == "operational"
    assert serviced["next_service_on"] == "2026-07-01"


def test_service_due_ordered_by_overdue(store: Store, plant: dict[str, object]) -> None:
    _pump(store, "PMP1", next_service_on="2026-01-10")
    _pump(store, "PMP2", next_service_on="2026-01-01")
    _pump(store, "PMP3", next_service_on="2027-01-01")
    due = assets.service_due(store, "2026-02-01")
    assert [a["code"] for a in due] == ["PMP2", "PMP1"]
    assert due[0]["days_overdue"] == 31


def test_asset_health_counts(store: Store, plant: dict[str, object]) -> None:
    _pump(store, "PMP1", criticality="critical")
    _pump(store, "PMP2")
    assets.set_asset_status(store, ACTOR, "PMP1", "failed")
    health = assets.asset_health(store, "NORTH")
    assert health["total"] == 2
    assert health["by_status"] == {"failed": 1, "operational": 1}
    assert health["high_criticality_failed"] == 1


def test_list_assets_filters(store: Store, plant: dict[str, object]) -> None:
    _pump(store, "PMP1", criticality="high")
    _pump(store, "PMP2", criticality="low")
    assert [a["code"] for a in assets.list_assets(store, criticality="high")] == ["PMP1"]
    with pytest.raises(DomainError):
        assets.list_assets(store, status="exploded")
