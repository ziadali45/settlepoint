"""Standby fuel tanks, readings, deliveries, quality and resilience."""

from __future__ import annotations

import pytest

from settlepoint import assets, fuel, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def tanked(store: Store, plant: dict[str, object]) -> Store:
    assets.create_asset(store, ACTOR, "GEN1", "NORTH", "Standby set", "generator")
    fuel.create_tank(
        store,
        ACTOR,
        "T1",
        "NORTH",
        "Main diesel",
        "diesel",
        10000.0,
        1000.0,
        2500.0,
        40.0,
        500.0,
        asset_code="GEN1",
        unit_cost_cents_per_litre=150,
    )
    return store


def expect(code: str, fn: object) -> None:
    with pytest.raises(DomainError) as exc:
        fn()  # type: ignore[operator]
    assert exc.value.code == code


def test_tank_values_and_refusals(tanked: Store) -> None:
    tank = fuel.get_tank(tanked, "T1")
    assert tank["asset_code"] == "GEN1" and tank["latest_level_litres"] is None
    assert tank["below_reserve"] is False and tank["level_pct_of_capacity"] is None
    assert [t["code"] for t in fuel.list_tanks(tanked, "NORTH", "in_service")] == ["T1"]
    assert fuel.burn_at_load_litres_per_hour(tank, 75.0) == pytest.approx(32.5)
    expect("invalid_input", lambda: fuel.burn_at_load_litres_per_hour(tank, 0.0))
    assets.create_asset(tanked, ACTOR, "PUMP1", "NORTH", "Pump", "pump")
    plants.create_plant(tanked, ACTOR, "SOUTH", "South Works", 10000.0)
    assets.create_asset(tanked, ACTOR, "GEN2", "SOUTH", "South set", "generator")
    create = fuel.create_tank
    for code, kind, reserve, reorder, asset, error in (
        ("T1", "diesel", 10.0, 20.0, None, "duplicate"),
        ("T9", "diesel", 20.0, 20.0, None, "invalid_input"),
        ("T9", "diesel", 10.0, 200.0, None, "invalid_input"),
        ("T9", "petrol", 10.0, 20.0, None, "invalid_input"),
        ("T9", "diesel", 10.0, 20.0, "PUMP1", "invalid_input"),
        ("T9", "diesel", 10.0, 20.0, "GEN2", "invalid_input"),
    ):
        expect(
            error,
            lambda c=code, k=kind, r=reserve, o=reorder, a=asset: create(
                tanked, ACTOR, c, "NORTH", "X", k, 100.0, r, o, 5.0, 50.0, asset_code=a
            ),
        )
    assert fuel.set_tank_status(tanked, ACTOR, "T1", "maintenance")["status"] == "maintenance"
    expect("invalid_transition", lambda: fuel.set_tank_status(tanked, ACTOR, "T1", "maintenance"))
    fuel.set_tank_status(tanked, ACTOR, "T1", "in_service")
    expect("not_found", lambda: fuel.get_tank(tanked, "NOPE"))


def test_readings_and_deliveries(tanked: Store) -> None:
    reading = fuel.record_reading(tanked, ACTOR, "R1", "T1", "2026-03-01", 4000.0)
    assert reading["level_pct_of_capacity"] == 40.0
    assert reading["headroom_litres"] == 6000.0 and reading["healthy"] is True
    low = fuel.record_reading(tanked, ACTOR, "R2", "T1", "2026-03-02", 2000.0)
    assert low["problems"] == ["below_reorder"]
    reserve = fuel.record_reading(tanked, ACTOR, "R3", "T1", "2026-03-03", 900.0)
    assert reserve["problems"] == ["below_reserve"]
    tank = fuel.get_tank(tanked, "T1")
    assert tank["latest_level_litres"] == 900.0 and tank["below_reserve"] is True
    assert [r["code"] for r in fuel.list_readings(tanked, "T1", "2026-03-02")] == ["R2", "R3"]
    expect(
        "invalid_input",
        lambda: fuel.record_reading(tanked, ACTOR, "R9", "T1", "2026-03-04", 10001.0),
    )
    expect("duplicate", lambda: fuel.record_reading(tanked, ACTOR, "R1", "T1", "2026-03-04", 100.0))
    deliver = fuel.record_delivery
    delivery = deliver(
        tanked, ACTOR, "D1", "T1", "2026-03-05", 3000.0, 1000.0, 3900.0, 150, supplier="FuelCo"
    )
    assert delivery["dipped_gain_litres"] == 2900.0
    assert delivery["variance_litres"] == -100.0
    assert delivery["variance_pct"] == -3.33
    assert delivery["problems"] == ["short_delivery"]
    assert delivery["cost_cents"] == 450000 and delivery["reconciled"] is False
    over = deliver(tanked, ACTOR, "D2", "T1", "2026-03-06", 1000.0, 3900.0, 5000.0, 150)
    assert over["problems"] == ["over_delivery"] and over["variance_pct"] == 10.0
    exact = deliver(tanked, ACTOR, "D3", "T1", "2026-03-07", 1000.0, 5000.0, 6000.0, 150)
    assert exact["reconciled"] is True
    assert len(fuel.list_deliveries(tanked, "T1", "2026-03-06")) == 2
    for invoiced, before, after in ((100.0, 6000.0, 6000.0), (5000.0, 6000.0, 11000.0)):
        expect(
            "invalid_input",
            lambda i=invoiced, b=before, a=after: deliver(
                tanked, ACTOR, "D9", "T1", "2026-03-08", i, b, a, 150
            ),
        )
    fuel.set_tank_status(tanked, ACTOR, "T1", "retired")
    expect("conflict", lambda: fuel.record_reading(tanked, ACTOR, "R9", "T1", "2026-03-09", 100.0))
