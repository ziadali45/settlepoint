"""Work-order costing: entries, variance, reconciliation, summaries."""

from __future__ import annotations

import pytest

from settlepoint import assets, costing, maintenance, people
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def order(store: Store, plant: dict[str, object]) -> dict[str, object]:
    assets.create_asset(store, ACTOR, "PUMP1", "NORTH", "Feed pump", "pump")
    people.create_operator(store, ACTOR, "OP1", "Olive Operator")
    return maintenance.create_work_order(
        store, ACTOR, "WO1", "NORTH", "Replace seals", asset_code="PUMP1"
    )


def test_labour_and_parts_round_half_up(store: Store, order: dict[str, object]) -> None:
    labour = costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 2.5, 4500, operator_code="OP1")
    assert labour["cost_cents"] == 11250
    part = costing.add_part(store, ACTOR, "WO1", "Seal kit", 3, 1999, supplier="Acme")
    assert part["cost_cents"] == 5997
    fractional = costing.add_part(store, ACTOR, "WO1", "Grease", 0.5, 333)
    assert fractional["cost_cents"] == 167
    cost = costing.work_order_cost(store, "WO1")
    assert cost["labour_hours"] == 2.5
    assert cost["labour_cents"] == 11250
    assert cost["parts_cents"] == 6164
    assert cost["total_cents"] == 17414
    assert cost["total"] == "174.14"
    assert cost["reconciled"] is True


def test_entry_validation(store: Store, order: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 25.0, 4500)
    with pytest.raises(DomainError):
        costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 0.0, 4500)
    with pytest.raises(DomainError):
        costing.add_part(store, ACTOR, "WO1", "  ", 1, 100)
    with pytest.raises(DomainError):
        costing.add_part(store, ACTOR, "WO1", "Bolt", 1, -5)
    maintenance.transition_work_order(store, ACTOR, "WO1", "cancelled")
    with pytest.raises(DomainError):
        costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 1.0, 4500)
    with pytest.raises(DomainError):
        costing.add_part(store, ACTOR, "WO1", "Bolt", 1, 100)


def test_estimate_variance_and_reconciliation(store: Store, order: dict[str, object]) -> None:
    costing.set_estimate(store, ACTOR, "WO1", 15000)
    costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 2.0, 5000)
    costing.add_part(store, ACTOR, "WO1", "Seal kit", 1, 8000)
    cost = costing.work_order_cost(store, "WO1")
    assert cost["estimate_cents"] == 15000
    assert cost["variance_cents"] == 3000
    assert cost["variance_pct"] == 20.0
    assert cost["over_estimate"] is True
    maintenance.transition_work_order(store, ACTOR, "WO1", "in_progress")
    maintenance.transition_work_order(store, ACTOR, "WO1", "completed", cost_cents=20000)
    done = costing.work_order_cost(store, "WO1")
    assert done["recorded_cost_cents"] == 20000
    assert done["reconciled"] is False
    assert done["unexplained_cents"] == 2000
    with pytest.raises(DomainError):
        costing.set_estimate(store, ACTOR, "WO1", 99999)


def test_plant_and_asset_summaries(store: Store, order: dict[str, object]) -> None:
    costing.set_estimate(store, ACTOR, "WO1", 20000)
    costing.add_labour(store, ACTOR, "WO1", "2026-03-01", 4.0, 5000)
    costing.add_part(store, ACTOR, "WO1", "Impeller", 1, 30000)
    summary = costing.plant_cost_summary(store, "NORTH")
    assert summary["orders"] == 1
    assert summary["labour_cents"] == 20000
    assert summary["parts_cents"] == 30000
    assert summary["total_cents"] == 50000
    assert summary["labour_share_pct"] == 40.0
    assert summary["variance_cents"] == 30000
    history = costing.asset_cost_history(store, "PUMP1")
    assert history["work_orders"] == 1
    assert history["lifetime_cost_cents"] == 50000
    assert history["orders"][0]["code"] == "WO1"
    assert history["maintenance_to_purchase_pct"] is None
