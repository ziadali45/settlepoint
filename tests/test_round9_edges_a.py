"""Edge branches for chemical supply, pump energy and resilience."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from settlepoint import chem_supply, chem_supply_risk, chemicals
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_coverage_branches import raises_code

TODAY = datetime.now(timezone.utc).date()
SOON = (TODAY + timedelta(days=10)).isoformat()


def seed_chemical(store: Store, code: str, stock: float, dose: float = 100.0) -> None:
    chemicals.create_chemical(store, ACTOR, code, code.title(), "kg")
    if stock + dose:
        chemicals.receive_stock(store, ACTOR, "NORTH", code, stock + dose)
    if dose:
        chemicals.dose_chemical(store, ACTOR, "NORTH", code, dose)


def seed_contract(
    store: Store,
    code: str,
    chemical: str,
    supplier: str,
    role: str = "primary",
    ends_on: str | None = None,
    lead_time_days: float | None = None,
) -> dict[str, object]:
    return chem_supply.create_contract(
        store,
        ACTOR,
        code,
        "NORTH",
        chemical,
        supplier,
        role,
        "1.50",
        "2026-01-01",
        ends_on=ends_on,
        lead_time_days=lead_time_days,
    )


def test_supplier_listing_and_contract_delivery_refusals(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    listed = chem_supply.list_suppliers(store)
    assert [(row["code"], row["contracts"], row["active_contracts"]) for row in listed] == [
        ("SUP1", 0, 0),
        ("SUP2", 0, 0),
    ]
    seed_chemical(store, "FERRIC", 1000.0)
    with raises_code("invalid_input"):
        seed_contract(store, "BAD", "FERRIC", "SUP1", ends_on="2025-12-31")
    contract = seed_contract(store, "CON1", "FERRIC", "SUP1", lead_time_days=2.5)
    assert contract["lead_time_days"] == 2.5
    assert contract["supplier_lead_time_days"] == 4.0
    assert contract["effective_lead_time_days"] == 2.5
    assert chem_supply.list_suppliers(store, "active")[0]["active_contracts"] == 1
    with raises_code("duplicate"):
        seed_contract(store, "CON1", "FERRIC", "SUP1")
    with raises_code("not_found"):
        chem_supply.get_contract(store, "GHOST")
    chem_supply.set_supplier_status(store, ACTOR, "SUP2", "suspended")
    assert [row["code"] for row in chem_supply.list_suppliers(store, "suspended")] == ["SUP2"]
    with raises_code("invalid_input"):
        chem_supply.record_delivery(
            store,
            ACTOR,
            "BAD1",
            "CON1",
            "2026-03-05",
            "2026-03-06",
            10.0,
            delivered_on="2026-03-04",
        )
    with raises_code("invalid_input"):
        chem_supply.record_delivery(
            store, ACTOR, "BAD2", "CON1", "2026-03-01", "2026-03-05", 10.0, accepted_qty=5.0
        )
    delivered = chem_supply.record_delivery(
        store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    assert (delivered["status"], delivered["fill_pct"], delivered["value_cents"]) == (
        "delivered",
        100.0,
        1500,
    )
    with raises_code("duplicate"):
        chem_supply.record_delivery(store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0)
    chem_supply.set_contract_status(store, ACTOR, "CON1", "expired")
    with raises_code("conflict"):
        chem_supply.record_delivery(store, ACTOR, "DLV2", "CON1", "2026-03-01", "2026-03-05", 10.0)


def test_risk_without_consumption_or_primary(store: Store, plant: dict[str, object]) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    seed_chemical(store, "LIME", 0.0, dose=0.0)
    seed_contract(store, "CON1", "LIME", "SUP1")
    with raises_code("conflict"):
        chem_supply_risk.reorder_point(
            store, "NORTH", "LIME", as_of=TODAY.isoformat(), window_days=10
        )
    risk = chem_supply_risk.shortage_risk(
        store, "NORTH", "LIME", as_of=TODAY.isoformat(), window_days=10
    )
    assert risk["cover_days"] is None
    assert risk["primary_on_time_pct"] is None
    assert (risk["risk_score"], risk["risk_band"]) == (50.0, "high")
    assert [(f["factor"], f["points"]) for f in risk["factors"]] == [
        ("no_consumption_history", 15.0),
        ("not_dual_sourced", 25.0),
        ("no_delivery_history", 10.0),
    ]
    seed_chemical(store, "ALUM", 0.0, dose=0.0)
    seed_contract(store, "CON2", "ALUM", "SUP1", role="alternate", ends_on=SOON)
    dual = chem_supply_risk.dual_sourcing_check(store, "NORTH", "ALUM", as_of=TODAY.isoformat())
    assert dual["dual_sourced"] is False
    assert dual["primary_contracts"] == []
    assert dual["alternate_contracts"] == ["CON2"]
    assert dual["expiring_contracts"] == ["CON2"]
    assert dual["problems"] == [
        "no_primary_contract",
        "single_supplier",
        "contract_expiring_within_30_days",
    ]


def test_risk_cover_below_lead_and_below_fourteen_days(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    seed_chemical(store, "FERRIC", 20.0)
    seed_contract(store, "CON1", "FERRIC", "SUP1")
    chem_supply.record_delivery(
        store, ACTOR, "DLV1", "CON1", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    low = chem_supply_risk.shortage_risk(
        store, "NORTH", "FERRIC", as_of=TODAY.isoformat(), window_days=10
    )
    assert (low["cover_days"], low["lead_time_days"], low["primary_on_time_pct"]) == (
        2.0,
        4.0,
        100.0,
    )
    assert (low["risk_score"], low["risk_band"]) == (65.0, "high")
    assert [f["factor"] for f in low["factors"]] == ["cover_below_lead_time", "not_dual_sourced"]
    seed_chemical(store, "ALUM", 100.0)
    seed_contract(store, "CON2", "ALUM", "SUP1", lead_time_days=2.0)
    seed_contract(store, "CON3", "ALUM", "SUP2", role="alternate")
    chem_supply.record_delivery(
        store, ACTOR, "DLV2", "CON2", "2026-03-01", "2026-03-05", 10.0, delivered_on="2026-03-04"
    )
    thin = chem_supply_risk.shortage_risk(
        store, "NORTH", "ALUM", as_of=TODAY.isoformat(), window_days=10
    )
    assert (thin["cover_days"], thin["lead_time_days"], thin["dual_sourced"]) == (10.0, 2.0, True)
    assert (thin["risk_score"], thin["risk_band"]) == (10.0, "low")
    assert [(f["factor"], f["points"]) for f in thin["factors"]] == [("cover_below_14_days", 10.0)]


def test_risk_expiring_contract_and_mediocre_on_time(
    store: Store, plant: dict[str, object]
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    seed_chemical(store, "FERRIC", 1000.0)
    seed_contract(store, "CON1", "FERRIC", "SUP1", ends_on=SOON)
    seed_contract(store, "CON2", "FERRIC", "SUP2", role="alternate")
    for index in range(10):
        delivered = "2026-03-07" if index == 9 else "2026-03-04"
        chem_supply.record_delivery(
            store,
            ACTOR,
            f"DLV{index}",
            "CON1",
            "2026-03-01",
            "2026-03-05",
            10.0,
            delivered_on=delivered,
        )
    dual = chem_supply_risk.dual_sourcing_check(store, "NORTH", "FERRIC", as_of=TODAY.isoformat())
    assert dual["dual_sourced"] is True
    assert dual["problems"] == ["contract_expiring_within_30_days"]
    risk = chem_supply_risk.shortage_risk(
        store, "NORTH", "FERRIC", as_of=TODAY.isoformat(), window_days=10
    )
    assert (risk["cover_days"], risk["primary_on_time_pct"]) == (100.0, 90.0)
    assert (risk["risk_score"], risk["risk_band"]) == (17.0, "low")
    assert [(f["factor"], f["points"]) for f in risk["factors"]] == [
        ("contract_expiring", 10.0),
        ("mediocre_on_time", 7.0),
    ]
