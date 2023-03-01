"""Chemicals: stock movements never go negative, reorder alerts, value."""

from __future__ import annotations

import pytest

from settlepoint import chemicals
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _ferric(store: Store) -> None:
    chemicals.create_chemical(
        store,
        ACTOR,
        "FECL3",
        "Ferric chloride",
        "kg",
        reorder_level=500.0,
        unit_cost_cents=85,
    )


def test_receive_and_dose(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    level = chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 2000.0)
    assert level["quantity"] == 2000.0
    assert level["below_reorder"] is False
    level = chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 250.0)
    assert level["quantity"] == 1750.0
    assert level["value_cents"] == 1750 * 85


def test_dosing_beyond_stock_fails_loudly(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 100.0)
    with pytest.raises(DomainError) as exc:
        chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 101.0)
    assert exc.value.code == "insufficient_stock"
    # The failed dose left stock untouched.
    assert chemicals.stock_level(store, "NORTH", "FECL3")["quantity"] == 100.0


def test_reorder_alerts(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 500.0)
    alerts = chemicals.reorder_alerts(store, "NORTH")
    assert [a["chemical_code"] for a in alerts] == ["FECL3"]
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 1.0)
    assert chemicals.reorder_alerts(store, "NORTH") == []


def test_movements_recorded_with_actor(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 100.0, "tanker")
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 40.0)
    movements = chemicals.list_movements(store, "NORTH")
    assert [m["reason"] for m in movements] == ["dosing", "delivery"]
    assert all(m["actor"] == ACTOR for m in movements)


def test_adjust_requires_reason_and_nonzero(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 100.0)
    level = chemicals.adjust_stock(store, ACTOR, "NORTH", "FECL3", -5.0, "wastage")
    assert level["quantity"] == 95.0
    with pytest.raises(DomainError):
        chemicals.adjust_stock(store, ACTOR, "NORTH", "FECL3", 0.0, "wastage")


def test_dosing_summary_totals(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 1000.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 300.0)
    summary = chemicals.dosing_summary(store, "NORTH")
    assert summary["stock_value_cents"] == 700 * 85
    reasons = {r["reason"]: r["net_delta"] for r in summary["movements_by_reason"]}
    assert reasons == {"delivery": 1000.0, "dosing": -300.0}


def test_unknown_chemical_or_plant(store: Store, plant: dict[str, object]) -> None:
    _ferric(store)
    with pytest.raises(DomainError) as exc:
        chemicals.receive_stock(store, ACTOR, "NORTH", "NOPE", 1.0)
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError):
        chemicals.create_chemical(store, ACTOR, "X", "X", "kg", unit_cost_cents=-1)
