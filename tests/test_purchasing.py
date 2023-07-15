"""Purchase orders: lifecycle, part receipt into stock, lateness."""

from __future__ import annotations

import pytest

from settlepoint import chemicals, purchasing
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def order(store: Store, plant: dict[str, object]) -> dict[str, object]:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric chloride", "kg")
    chemicals.create_chemical(store, ACTOR, "LIME", "Hydrated lime", "kg")
    return purchasing.create_order(
        store,
        ACTOR,
        "PO1",
        "NORTH",
        "ChemSupply Ltd",
        [("FERRIC", 1000.0, 250), ("LIME", 500.0, 80)],
        expected_on="2026-03-10",
    )


def test_order_totals_and_receipt(store: Store, order: dict[str, object]) -> None:
    assert order["status"] == "draft"
    assert order["total_cents"] == 1000 * 250 + 500 * 80
    with pytest.raises(DomainError):
        purchasing.receive_line(store, ACTOR, "PO1", 1, 100.0)
    placed = purchasing.transition_order(store, ACTOR, "PO1", "ordered", "2026-03-01")
    assert placed["ordered_on"] == "2026-03-01"
    part = purchasing.receive_line(store, ACTOR, "PO1", 1, 400.0, "2026-03-05")
    assert part["status"] == "part_received"
    assert chemicals.stock_level(store, "NORTH", "FERRIC")["quantity"] == 400.0
    with pytest.raises(DomainError):
        purchasing.receive_line(store, ACTOR, "PO1", 1, 601.0)
    purchasing.receive_line(store, ACTOR, "PO1", 1, 600.0, "2026-03-06")
    done = purchasing.receive_line(store, ACTOR, "PO1", 2, 500.0, "2026-03-07")
    assert done["status"] == "received"
    assert done["received_on"] == "2026-03-07"
    assert chemicals.stock_level(store, "NORTH", "LIME")["quantity"] == 500.0


def test_late_orders_and_validation(store: Store, order: dict[str, object]) -> None:
    purchasing.transition_order(store, ACTOR, "PO1", "ordered", "2026-03-01")
    assert purchasing.late_orders(store, "2026-03-10") == []
    late = purchasing.late_orders(store, "2026-03-15")
    assert late[0]["code"] == "PO1"
    assert late[0]["days_late"] == 5
    assert late[0]["outstanding_lines"] == 2
    with pytest.raises(DomainError):
        purchasing.create_order(store, ACTOR, "PO2", "NORTH", "X", [])
    with pytest.raises(DomainError):
        purchasing.create_order(store, ACTOR, "PO2", "NORTH", "X", [("MISSING", 1.0, 100)])
    listed = purchasing.list_orders(store, "NORTH", status="ordered")
    assert [row["code"] for row in listed] == ["PO1"]
