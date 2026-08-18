"""Standby fuel tanks, readings, deliveries, quality and resilience."""

from __future__ import annotations

import pytest

from settlepoint import assets, fuel, fuel_autonomy, fuel_reports, fuel_resilience, plants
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


def test_consumption_and_quality(tanked: Store) -> None:
    record = fuel_resilience.record_consumption
    used = record(
        tanked,
        ACTOR,
        "C1",
        "T1",
        "2026-03-01",
        90.0,
        run_hours=2.0,
        load_pct=100.0,
        reason="outage",
    )
    assert used["expected_litres"] == 80.0 and used["variance_pct"] == 12.5
    assert used["burn_litres_per_hour"] == 45.0 and used["expected_burn"] is True
    greedy = record(tanked, ACTOR, "C2", "T1", "2026-03-02", 120.0, run_hours=2.0, load_pct=100.0)
    assert greedy["problems"] == ["excessive_burn"] and greedy["variance_pct"] == 50.0
    idle = record(tanked, ACTOR, "C3", "T1", "2026-03-03", 10.0)
    assert idle["expected_litres"] is None and idle["burn_litres_per_hour"] is None
    assert len(fuel_resilience.list_consumption(tanked, "T1", "2026-03-02")) == 2
    expect(
        "invalid_input",
        lambda: record(tanked, ACTOR, "C9", "T1", "2026-03-04", 10.0, load_pct=120.0),
    )
    expect(
        "invalid_input",
        lambda: record(tanked, ACTOR, "C9", "T1", "2026-03-04", 10.0, reason="joyride"),
    )
    quality = fuel_resilience.record_quality(
        tanked, ACTOR, "Q1", "T1", "2026-03-01", 100.0, 10.0, polished_litres=500.0
    )
    assert quality["passed"] is True and quality["polished"] is True
    assert quality["next_due_on"] == "2026-08-28"
    failed = fuel_resilience.record_quality(tanked, ACTOR, "Q2", "T1", "2026-03-02", 300.0, 30.0)
    assert failed["problems"] == ["water_content_high", "sediment_high"]
    assert len(fuel_resilience.list_quality(tanked, "T1", "2026-03-02")) == 1
    expect(
        "invalid_input",
        lambda: fuel_resilience.record_quality(
            tanked, ACTOR, "Q9", "T1", "2026-03-03", 10.0, 5.0, polished_litres=20000.0
        ),
    )


def test_autonomy_exact(tanked: Store) -> None:
    unknown = fuel_autonomy.fuel_autonomy(tanked, "T1", as_of="2026-03-01")
    assert unknown["partial"] is True and unknown["autonomy_hours"] is None
    fuel.record_reading(tanked, ACTOR, "R1", "T1", "2026-03-01", 4000.0)
    fuel_resilience.record_consumption(
        tanked, ACTOR, "C1", "T1", "2026-02-15", 90.0, run_hours=2.0, load_pct=100.0
    )
    autonomy = fuel_autonomy.fuel_autonomy(tanked, "T1", 75.0, 72.0, "2026-03-01")
    assert autonomy["burn_litres_per_hour"] == 32.5
    assert autonomy["usable_litres"] == 3000.0 and autonomy["deficit_litres"] == 0.0
    assert autonomy["autonomy_hours"] == 92.31 and autonomy["autonomy_days"] == 3.85
    assert autonomy["hours_to_empty"] == 123.08 and autonomy["meets_target"] is True
    assert autonomy["measured_burn_litres_per_hour"] == 45.0
    fuel.record_reading(tanked, ACTOR, "R2", "T1", "2026-03-02", 900.0)
    low = fuel_autonomy.fuel_autonomy(tanked, "T1", 75.0, 72.0, "2026-03-02")
    assert low["usable_litres"] == -100.0 and low["deficit_litres"] == 100.0
    assert low["autonomy_hours"] == 0.0 and low["meets_target"] is False
    expect("invalid_input", lambda: fuel_autonomy.fuel_autonomy(tanked, "T1", 75.0, 0.0))


def test_reorder_reconciliation_summary_watchlist_trend(tanked: Store) -> None:
    fuel.record_reading(tanked, ACTOR, "R1", "T1", "2026-03-01", 2000.0)
    fuel.record_delivery(tanked, ACTOR, "D1", "T1", "2025-08-01", 3000.0, 0.0, 2900.0, 150)
    fuel_resilience.record_consumption(tanked, ACTOR, "C1", "T1", "2026-02-01", 900.0)
    reorder = fuel_reports.fuel_reorder(tanked, "NORTH", "2026-03-01")
    entry = reorder["reorder"][0]
    assert entry["state"] == "below_reorder"
    assert entry["fill_to_capacity_litres"] == 8000.0
    assert entry["order_cost_cents"] == 1200000
    assert entry["days_of_cover"] == 200.0
    assert entry["stale_fuel"] is True and entry["fuel_age_days"] == 212
    assert "quality_never_tested" in entry["problems"]
    assert "autonomy_below_72h" in entry["problems"]
    reconciliation = fuel_reports.fuel_reconciliation(tanked, "NORTH")
    assert reconciliation["invoiced_litres"] == 3000.0
    assert reconciliation["dipped_gain_litres"] == 2900.0
    assert reconciliation["variance_pct"] == -3.33
    assert reconciliation["flagged"] == ["D1"] and reconciliation["cost_cents"] == 450000
    assert fuel_reports.fuel_reconciliation(tanked, "SOUTH")["partial"] is True
    summary = fuel_reports.fuel_summary(tanked, "NORTH", "2026-03-01")
    assert summary["stored_litres"] == 2000.0 and summary["below_reorder"] == ["T1"]
    assert summary["stale_fuel"] == ["T1"] and summary["quality_problems"] == ["T1"]
    assert summary["mean_autonomy_hours_at_75pct"] == 30.77
    assert summary["tanks_with_problems"] == 1 and summary["partial"] is False
    watchlist = fuel_reports.fuel_watchlist(tanked, "NORTH", "2026-03-01")
    assert [e["tank_code"] for e in watchlist["watchlist"]] == ["T1"]
    trend = fuel_reports.fuel_trend(tanked, "NORTH")
    assert [m["month"] for m in trend["months"]] == ["2025-08", "2026-02"]
    assert trend["months"][0]["delivered_litres"] == 2900.0
    assert trend["months"][1]["consumption_litres"] == 900.0
    assert fuel_reports.fuel_trend(tanked, "SOUTH")["partial"] is True
    fuel.create_tank(
        tanked, ACTOR, "T2", "NORTH", "Day tank", "hvo", 1000.0, 100.0, 300.0, 10.0, 100.0
    )
    unknown = fuel_reports.fuel_reorder(tanked, "NORTH", "2026-03-01")
    states = {e["tank_code"]: e["state"] for e in unknown["reorder"]}
    assert states == {"T1": "below_reorder", "T2": "unknown"}
    assert unknown["partial"] is True


def test_entry_problem_branches(tanked: Store) -> None:
    fuel.record_reading(tanked, ACTOR, "R1", "T1", "2026-03-01", 900.0)
    fuel_resilience.record_quality(tanked, ACTOR, "Q1", "T1", "2026-03-01", 300.0, 10.0)
    fuel.create_tank(
        tanked, ACTOR, "T2", "NORTH", "Day tank", "hvo", 1000.0, 100.0, 300.0, 10.0, 100.0
    )
    fuel.record_reading(tanked, ACTOR, "R2", "T2", "2026-04-25", 900.0)
    fuel_resilience.record_quality(tanked, ACTOR, "Q2", "T2", "2025-01-01", 50.0, 5.0)
    fuel.record_delivery(tanked, ACTOR, "D2", "T2", "2026-04-01", 100.0, 800.0, 900.0, 150)
    fuel.create_tank(
        tanked, ACTOR, "T3", "NORTH", "Spare", "kerosene", 500.0, 50.0, 150.0, 5.0, 50.0
    )
    reorder = fuel_reports.fuel_reorder(tanked, "NORTH", "2026-05-01")
    by_code = {entry["tank_code"]: entry for entry in reorder["reorder"]}
    assert set(by_code) == {"T1", "T3"}
    assert by_code["T1"]["state"] == "below_reserve"
    assert by_code["T1"]["problems"] == [
        "stale_reading",
        "below_reserve",
        "quality_failed",
        "never_delivered",
        "autonomy_below_72h",
    ]
    assert by_code["T3"]["state"] == "unknown"
    assert "no_reading" in by_code["T3"]["problems"]
    watchlist = fuel_reports.fuel_watchlist(tanked, "NORTH", "2026-05-01")
    watched = {entry["tank_code"]: entry["problems"] for entry in watchlist["watchlist"]}
    assert watched["T2"] == ["quality_overdue"]
