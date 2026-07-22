"""Chemical supply resilience: contracts, deliveries, cover, risk."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from settlepoint import (
    chem_supply,
    chem_supply_deliveries,
    chem_supply_reports,
    chem_supply_risk,
    chem_supply_shortage,
    chemicals,
    plants,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

TODAY = datetime.now(timezone.utc).date().isoformat()


def seed_supply(store: Store) -> None:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric chloride", "kg")
    chemicals.create_chemical(store, ACTOR, "ALUM", "Aluminium sulphate", "kg")
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    chem_supply.create_contract(
        store,
        ACTOR,
        "CON1",
        "NORTH",
        "FERRIC",
        "SUP1",
        "primary",
        "1.50",
        "2026-01-01",
        ends_on="2027-12-31",
        min_order_qty=200.0,
    )
    chem_supply.create_contract(
        store, ACTOR, "CON2", "NORTH", "FERRIC", "SUP2", "alternate", "1.80", "2026-01-01"
    )
    chem_supply.create_contract(
        store,
        ACTOR,
        "CON3",
        "NORTH",
        "ALUM",
        "SUP1",
        "primary",
        "1.50",
        "2026-01-01",
        min_order_qty=200.0,
    )
    chemicals.receive_stock(store, ACTOR, "NORTH", "FERRIC", 1100.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FERRIC", 100.0)
    chemicals.receive_stock(store, ACTOR, "NORTH", "ALUM", 150.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "ALUM", 100.0)


def seed_deliveries(store: Store) -> None:
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 100.0, delivered_on="2026-03-04"
    )
    chem_supply_deliveries.record_delivery(
        store,
        ACTOR,
        "DLV2",
        "CON1",
        "2026-03-01",
        "2026-03-05",
        100.0,
        delivered_on="2026-03-07",
        accepted_qty=80.0,
    )
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV3", "CON1", "2026-03-10", "2026-03-15", 100.0
    )


def test_suppliers_contracts_and_deliveries(store: Store, plant: dict[str, object]) -> None:
    seed_supply(store)
    seed_deliveries(store)
    supplier = chem_supply.get_supplier(store, "SUP1")
    assert (supplier["contracts"], supplier["active_contracts"]) == (2, 2)
    contracts = chem_supply.list_contracts(store, "NORTH", "FERRIC")
    assert [(row["code"], row["role"], row["unit_price"]) for row in contracts] == [
        ("CON2", "alternate", "1.80"),
        ("CON1", "primary", "1.50"),
    ]
    assert contracts[1]["effective_lead_time_days"] == 4.0
    deliveries = chem_supply_deliveries.list_deliveries(store, contract_code="CON1")
    by_code = {row["code"]: row for row in deliveries}
    assert by_code["DLV1"]["status"] == "delivered"
    assert by_code["DLV1"]["on_time"] is True
    assert by_code["DLV1"]["actual_lead_time_days"] == 3
    assert by_code["DLV1"]["value_cents"] == 15000
    assert by_code["DLV2"]["status"] == "partial"
    assert by_code["DLV2"]["late_days"] == 2
    assert by_code["DLV2"]["fill_pct"] == 80.0
    assert by_code["DLV3"]["status"] == "pending"
    assert by_code["DLV3"]["on_time"] is False


def test_supplier_reliability(store: Store, plant: dict[str, object]) -> None:
    seed_supply(store)
    seed_deliveries(store)
    reliability = chem_supply_deliveries.supplier_reliability(store, "SUP1")
    counts = [reliability[key] for key in ("deliveries", "completed", "pending", "on_time", "late")]
    assert counts == [3, 2, 1, 1, 1]
    assert reliability["on_time_pct"] == 50.0
    assert reliability["fill_pct"] == 90.0
    assert reliability["avg_actual_lead_time_days"] == 4.5
    assert reliability["avg_late_days"] == 1.0
    assert reliability["partial"] is False
    empty = chem_supply_deliveries.supplier_reliability(store, "SUP2")
    assert empty["on_time_pct"] is None
    assert empty["partial"] is True


def test_cover_reorder_dual_and_risk(store: Store, plant: dict[str, object]) -> None:
    seed_supply(store)
    seed_deliveries(store)
    cover = chem_supply_risk.stock_cover(store, "NORTH", "FERRIC", as_of=TODAY, window_days=10)
    assert cover["mean_daily_use"] == 10.0
    assert cover["sigma_daily_use"] == 30.0
    assert cover["stock_quantity"] == 1000.0
    assert cover["cover_days"] == 100.0
    assert cover["lead_time_days"] == 4.0
    assert cover["cover_below_lead_time"] is False
    reorder = chem_supply_risk.reorder_point(store, "NORTH", "FERRIC", as_of=TODAY, window_days=10)
    assert reorder["safety_stock"] == 99.0
    assert reorder["reorder_point"] == 139.0
    assert reorder["needs_order"] is False
    assert reorder["recommended_order_qty"] == 0.0
    alum = chem_supply_risk.reorder_point(store, "NORTH", "ALUM", as_of=TODAY, window_days=10)
    assert alum["cover_days"] == 5.0
    assert alum["needs_order"] is True
    assert alum["recommended_order_qty"] == 200.0
    assert alum["order_value_cents"] == 30000
    dual = chem_supply_shortage.dual_sourcing_check(store, "NORTH", "FERRIC", as_of=TODAY)
    assert dual["dual_sourced"] is True
    assert dual["suppliers"] == ["SUP1", "SUP2"]
    assert dual["problems"] == []
    single = chem_supply_shortage.dual_sourcing_check(store, "NORTH", "ALUM", as_of=TODAY)
    assert single["dual_sourced"] is False
    assert single["problems"] == ["no_alternate_contract", "single_supplier"]
    risk = chem_supply_shortage.shortage_risk(store, "NORTH", "FERRIC", as_of=TODAY, window_days=10)
    assert risk["risk_score"] == 15.0
    assert risk["risk_band"] == "low"
    alum_risk = chem_supply_shortage.shortage_risk(
        store, "NORTH", "ALUM", as_of=TODAY, window_days=10
    )
    assert alum_risk["risk_score"] == 60.0
    assert alum_risk["risk_band"] == "high"
    assert [factor["factor"] for factor in alum_risk["factors"]] == [
        "cover_below_twice_lead_time",
        "not_dual_sourced",
        "poor_on_time",
    ]


def test_chem_supply_validation(store: Store, plant: dict[str, object]) -> None:
    seed_supply(store)
    with pytest.raises(DomainError) as exc:
        chem_supply.create_contract(
            store, ACTOR, "BAD", "NORTH", "FERRIC", "SUP1", "primary", "1.234", "2026-01-01"
        )
    assert exc.value.code == "invalid_input"
    chem_supply.set_supplier_status(store, ACTOR, "SUP2", "suspended")
    with pytest.raises(DomainError) as exc:
        chem_supply.create_contract(
            store, ACTOR, "BAD2", "NORTH", "ALUM", "SUP2", "alternate", "1.00", "2026-01-01"
        )
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        chem_supply_deliveries.record_delivery(
            store, ACTOR, "BAD3", "CON1", "2026-03-05", "2026-03-01", 10.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        chem_supply_deliveries.record_delivery(
            store,
            ACTOR,
            "BAD4",
            "CON1",
            "2026-03-01",
            "2026-03-05",
            10.0,
            delivered_on="2026-03-04",
            accepted_qty=11.0,
        )
    assert exc.value.code == "invalid_input"
    rejected = chem_supply_deliveries.record_delivery(
        store,
        ACTOR,
        "DLVR",
        "CON1",
        "2026-03-01",
        "2026-03-05",
        10.0,
        delivered_on="2026-03-04",
        accepted_qty=0.0,
    )
    assert rejected["status"] == "rejected"
    chemicals.create_chemical(store, ACTOR, "LIME", "Lime", "kg")
    with pytest.raises(DomainError) as exc:
        chem_supply_risk.reorder_point(store, "NORTH", "LIME", as_of=TODAY, window_days=10)
    assert exc.value.code == "conflict"
    cover = chem_supply_risk.stock_cover(store, "NORTH", "LIME", as_of=TODAY, window_days=10)
    assert cover["cover_days"] is None
    assert cover["partial"] is True
    with pytest.raises(DomainError) as exc:
        chem_supply_risk.reorder_point(
            store, "NORTH", "FERRIC", as_of=TODAY, window_days=10, service_level=80
        )
    assert exc.value.code == "invalid_input"


def test_chem_supply_reports(store: Store, plant: dict[str, object]) -> None:
    seed_supply(store)
    seed_deliveries(store)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    summary = chem_supply_reports.chem_supply_summary(store, "NORTH", "2026-03-01", TODAY)
    assert summary["deliveries"] == 3
    assert summary["completed"] == 2
    assert summary["on_time_pct"] == 50.0
    assert summary["spend_cents"] == 27000
    assert summary["spend"] == "270.00"
    assert summary["active_contracts"] == 3
    assert summary["suppliers"] == 2
    assert summary["at_risk_chemicals"] == []
    assert summary["max_risk_score"] == 40.0
    trend = chem_supply_reports.chem_supply_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03"]
    assert trend["total_spend_cents"] == 27000
    compare = chem_supply_reports.compare_chem_supply(store, "2026-03-01", TODAY)
    assert compare["best_on_time_plant"] == "NORTH"
    assert compare["plants"][1]["plant_code"] == "SOUTH"
    assert compare["partial"] is True
