"""Batched entity listing: query count must not grow with row count."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from settlepoint import (
    chem_supply,
    chem_supply_deliveries,
    chem_supply_reports,
    chem_supply_shortage,
    chemicals,
    clarifier,
    fog,
    specs,
)
from settlepoint.store import Store
from tests.conftest import ACTOR


@contextmanager
def counted_queries(store: Store, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, int]]:
    """Count store read calls made inside the block.

    Per-row latest fetching shows up here as one ``query_one`` per
    listed asset; the batched shape makes a fixed number of
    ``query_all`` calls however many assets are listed.
    """
    counts = {"query_all": 0, "query_one": 0}
    real_all = store.query_all
    real_one = store.query_one

    def counting_all(sql: str, params: Any = ()) -> list[dict[str, Any]]:
        counts["query_all"] += 1
        return real_all(sql, params)

    def counting_one(sql: str, params: Any = ()) -> dict[str, Any] | None:
        counts["query_one"] += 1
        return real_one(sql, params)

    monkeypatch.setattr(store, "query_all", counting_all)
    monkeypatch.setattr(store, "query_one", counting_one)
    yield counts


def test_clarifier_list_batches_latest_readings(
    store: Store, plant: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(1, 6):
        code = f"CL{index}"
        clarifier.create_clarifier(store, ACTOR, code, "NORTH", f"Clarifier {index}", 800.0)
        clarifier.record_reading(store, ACTOR, code, "2026-03-01", 9600.0, 3000.0)
        clarifier.record_reading(store, ACTOR, code, "2026-03-02", 19200.0, 3000.0)
    with counted_queries(store, monkeypatch) as counts:
        listed = clarifier.list_clarifiers(store, "NORTH")
    assert counts["query_one"] == 0
    assert counts["query_all"] == 2  # asset rows plus one batched latest query
    assert [row["code"] for row in listed] == ["CL1", "CL2", "CL3", "CL4", "CL5"]
    assert all(row["latest_read_on"] == "2026-03-02" for row in listed)
    assert all(row["latest_sor_m_h"] == pytest.approx(1.0) for row in listed)
    assert listed[0] == clarifier.get_clarifier(store, "CL1")


def test_trap_list_batches_inspection_and_service(
    store: Store, plant: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(1, 5):
        code = f"GT{index}"
        fog.create_trap(store, ACTOR, code, "NORTH", f"Cafe {index}", 1000.0)
        fog.record_inspection(store, ACTOR, f"I{index}", code, "2026-03-01", 10.0)
        fog.record_service(store, ACTOR, f"S{index}", code, "2026-03-03", 300.0)
    with counted_queries(store, monkeypatch) as counts:
        listed = fog.list_traps(store, "NORTH")
    assert counts["query_one"] == 0
    assert counts["query_all"] == 3  # trap rows plus one query per latest source
    assert [row["last_serviced_on"] for row in listed] == ["2026-03-03"] * 4
    assert [row["next_service_due_on"] for row in listed] == ["2026-06-01"] * 4
    assert listed[0] == fog.get_trap(store, "GT1")


def _seed_chemical(store: Store, index: int) -> str:
    code = f"CHEM{index}"
    chemicals.create_chemical(store, ACTOR, code, f"Chemical {index}", "kg")
    chem_supply.create_contract(
        store, ACTOR, f"PC{index}", "NORTH", code, "SUP1", "primary", "1.50", "2026-01-01"
    )
    if index % 2:
        chem_supply.create_contract(
            store, ACTOR, f"AC{index}", "NORTH", code, "SUP2", "alternate", "1.80", "2026-01-01"
        )
    chemicals.receive_stock(store, ACTOR, "NORTH", code, 100.0 * index)
    chemicals.dose_chemical(store, ACTOR, "NORTH", code, 10.0)
    return code


def test_chem_supply_summary_batches_shortage_risk(
    store: Store, plant: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    chem_supply.create_supplier(store, ACTOR, "SUP1", "Primary Chemicals", 4.0)
    chem_supply.create_supplier(store, ACTOR, "SUP2", "Alternate Chemicals", 7.0)
    codes = [_seed_chemical(store, index) for index in range(1, 4)]
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV1", "PC1", "2026-03-01", "2026-03-05", 100.0, delivered_on="2026-03-04"
    )
    chem_supply_deliveries.record_delivery(
        store, ACTOR, "DLV2", "PC1", "2026-03-01", "2026-03-05", 100.0, delivered_on="2026-03-07"
    )
    today = specs.as_of_day(None).isoformat()
    first = chem_supply_reports.chem_supply_summary(store, "NORTH", "2026-03-01", today)
    with counted_queries(store, monkeypatch) as counts:
        chem_supply_reports.chem_supply_summary(store, "NORTH", "2026-03-01", today)
    monkeypatch.undo()
    codes += [_seed_chemical(store, index) for index in range(4, 7)]
    with counted_queries(store, monkeypatch) as grown_counts:
        summary = chem_supply_reports.chem_supply_summary(store, "NORTH", "2026-03-01", today)
    # Plant lookup and the two summary aggregates; chemical rows,
    # units, consumption, stock, contracts and reliability once
    # each, however many chemicals are under contract.
    assert counts == {"query_all": 6, "query_one": 4}
    assert grown_counts == counts
    assert first["chemicals"] == 3
    assert [risk["chemical_code"] for risk in summary["risks"]] == codes
    assert summary["risks"] == [
        chem_supply_shortage.shortage_risk(store, "NORTH", code, as_of=today) for code in codes
    ]
