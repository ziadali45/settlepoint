"""Valorisation: grading, mass balance, dispatch value, diversion."""

from __future__ import annotations

import pytest

from settlepoint import plants, valorisation, valorisation_batches, valorisation_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _outlet(store: Store, code: str = "AGG", route: str = "aggregate_reuse") -> dict[str, object]:
    return valorisation.create_outlet(
        store,
        ACTOR,
        code,
        "NORTH",
        f"{code} outlet",
        route,
        outlet_distance_km=10.0,
        outlet_monthly_capacity_tonnes=100.0,
        outlet_revenue_per_tonne="12.00",
        outlet_gate_fee_per_tonne="2.00",
        outlet_haul_per_tonne_km="0.10",
        outlet_avoided_landfill_per_tonne="40.00",
        outlet_contract_start="2026-01-01",
        outlet_contract_end="2026-12-31",
    )


def _batch(store: Store, code: str = "B1", organic: float = 2.0) -> dict[str, object]:
    return valorisation_batches.create_batch(
        store,
        ACTOR,
        code,
        "NORTH",
        "washed_grit",
        "2026-03-01",
        100.0,
        70.0,
        20.0,
        10.0,
        organic,
        0.5,
    )


def test_grading_bands() -> None:
    assert valorisation.grade_batch("washed_grit", 3.0, 1.0) == "A"
    assert valorisation.grade_batch("washed_grit", 8.0, 3.0) == "B"
    assert valorisation.grade_batch("washed_grit", 15.0, 8.0) == "C"
    assert valorisation.grade_batch("washed_grit", 15.1, 0.5) == "reject"
    assert valorisation.grade_batch("screenings", 60.0, 2.0) == "A"
    assert valorisation.grade_batch("screenings", 60.0, 10.1) == "reject"


def test_batch_mass_balance_and_dispatch_value(store: Store, plant: dict[str, object]) -> None:
    _outlet(store)
    batch = _batch(store)
    assert batch["grade"] == "A"
    assert batch["process_loss_tonnes"] == 10.0
    assert batch["product_yield_pct"] == 70.0
    assert batch["dry_product_tonnes"] == 63.0
    check = valorisation.check_route(store, "B1", "AGG")
    assert check["eligible"] is True
    assert check["route_criteria"]["max_organic_pct"] == 5.0
    dispatch = valorisation_batches.record_dispatch(
        store, ACTOR, "D1", "B1", "AGG", "2026-03-05", 50.0
    )
    # 50 t: revenue 600.00, avoided 2000.00, gate 100.00, haul 50.00.
    assert dispatch["revenue_cents"] == 60000
    assert dispatch["avoided_landfill_cents"] == 200000
    assert dispatch["gate_fee_cents"] == 10000
    assert dispatch["haul_cost_cents"] == 5000
    assert dispatch["net_cents"] == 245000
    assert dispatch["net_per_tonne"] == "49.00"
    assert dispatch["diverted"] is True
    after = valorisation_batches.get_batch(store, "B1")
    assert after["remaining_product_tonnes"] == 20.0
    assert after["diversion_of_product_pct"] == 71.4
    outlet = valorisation.get_outlet(store, "AGG")
    assert outlet["accepted_tonnes"] == 50.0
    assert outlet["net_value"] == "2450.00"


def test_summary_trend_compare(store: Store, plant: dict[str, object]) -> None:
    _outlet(store)
    _outlet(store, "FILL", "landfill")
    _batch(store)
    valorisation_batches.record_dispatch(store, ACTOR, "D1", "B1", "AGG", "2026-03-05", 50.0)
    valorisation_batches.record_dispatch(store, ACTOR, "D2", "B1", "FILL", "2026-03-06", 20.0)
    summary = valorisation_reports.valorisation_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["inlet_wet_tonnes"] == 100.0
    assert summary["diverted_tonnes"] == 50.0
    assert summary["landfill_tonnes"] == 20.0
    assert summary["diversion_pct"] == 71.4
    assert summary["grades"] == [{"grade": "A", "batches": 1, "product_tonnes": 70.0}]
    assert summary["partial"] is False
    trend = valorisation_reports.valorisation_trend(store, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["months"][0]["diversion_pct"] == 71.4
    assert trend["best_month"] == "2026-03"
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = valorisation_reports.compare_valorisation(store, "2026-03-01", "2026-03-31")
    assert compared["best_diversion"] == "NORTH"
    assert compared["partial"] is True


def test_rejected_load_and_refusals(store: Store, plant: dict[str, object]) -> None:
    _outlet(store)
    _batch(store, "DIRTY", organic=20.0)
    check = valorisation.check_route(store, "DIRTY", "AGG")
    assert check["eligible"] is False
    assert "organic_above_route_limit" in check["problems"]
    assert "reject_grade" in check["problems"]
    with pytest.raises(DomainError) as exc:
        valorisation_batches.record_dispatch(store, ACTOR, "D1", "DIRTY", "AGG", "2026-03-05", 10.0)
    assert exc.value.code == "conflict"
    rejected = valorisation_batches.record_dispatch(
        store, ACTOR, "D2", "DIRTY", "AGG", "2026-03-05", 10.0, dispatch_outcome="rejected"
    )
    assert rejected["status"] == "rejected"
    assert rejected["revenue_cents"] == 0
    assert rejected["haul_cost_cents"] == 1000
    assert rejected["net_cents"] == -1000
    batch = valorisation_batches.get_batch(store, "DIRTY")
    assert batch["remaining_product_tonnes"] == 70.0
    with pytest.raises(DomainError):
        valorisation_batches.create_batch(
            store,
            ACTOR,
            "OVER",
            "NORTH",
            "washed_grit",
            "2026-03-01",
            10.0,
            8.0,
            5.0,
            10.0,
            2.0,
            0.5,
        )
    with pytest.raises(DomainError):
        valorisation_batches.record_dispatch(store, ACTOR, "D3", "DIRTY", "AGG", "2026-02-01", 1.0)
    valorisation.set_outlet_status(store, ACTOR, "AGG", "suspended")
    with pytest.raises(DomainError):
        valorisation_batches.record_dispatch(store, ACTOR, "D4", "DIRTY", "AGG", "2026-03-06", 1.0)
    assert len(valorisation.list_outlets(store, "NORTH", "suspended")) == 1
    assert len(valorisation_batches.list_batches(store, "NORTH", "washed_grit")) == 1
    assert len(valorisation_reports.list_dispatches(store, "NORTH", status="rejected")) == 1


def test_compost_route_screenings(store: Store, plant: dict[str, object]) -> None:
    _outlet(store, "COMP", "compost_feedstock")
    batch = valorisation_batches.create_batch(
        store, ACTOR, "SCR1", "NORTH", "screenings", "2026-03-01", 50.0, 40.0, 5.0, 50.0, 45.0, 3.0
    )
    assert batch["grade"] == "B"
    assert batch["organic_tonnes"] == 18.0
    check = valorisation.check_route(store, "SCR1", "COMP")
    assert check["eligible"] is True
    dispatch = valorisation_batches.record_dispatch(
        store, ACTOR, "D1", "SCR1", "COMP", "2026-03-04", 40.0
    )
    assert dispatch["diverted"] is True
    summary = valorisation_reports.valorisation_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["by_route"][0]["route"] == "compost_feedstock"
    assert summary["diversion_pct"] == 100.0
