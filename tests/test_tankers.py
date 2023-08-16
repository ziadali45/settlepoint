"""Tanker scheduling: capacity, windows, lifecycle and reporting."""

from __future__ import annotations

import pytest

from settlepoint import chemicals, sludge, tankers
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def fleet(store: Store, plant: dict[str, object]) -> None:
    tankers.create_tanker(store, ACTOR, "TK1", "Big tanker", 30.0, home_plant_code="NORTH")
    tankers.create_tanker(store, ACTOR, "TK2", "Small tanker", 12.0, compartment_count=2)
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 40.0, 25.0)
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric chloride", "kg")


def test_tanker_register_validation(store: Store, fleet: None) -> None:
    assert [t["code"] for t in tankers.list_tankers(store)] == ["TK1", "TK2"]
    assert tankers.list_tankers(store, "maintenance") == []
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK1", "Duplicate", 10.0)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK3", "No capacity", 0.0)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, ACTOR, "TK3", "Too many pots", 10.0, compartment_count=9)
    with pytest.raises(DomainError):
        tankers.create_tanker(store, None, "TK3", "No actor", 10.0)
    with pytest.raises(DomainError):
        tankers.get_tanker(store, "NOPE")


def test_schedule_sludge_and_chemical_jobs(store: Store, fleet: None) -> None:
    job = tankers.schedule_job(
        store,
        ACTOR,
        "J1",
        "TK1",
        "NORTH",
        "sludge_out",
        "2026-03-05",
        20.0,
        window_start="06:00",
        window_end="10:00",
        sludge_batch_code="SB1",
        destination="Land bank A",
    )
    assert job["status"] == "planned"
    assert job["sludge_batch_code"] == "SB1"
    delivery = tankers.schedule_job(
        store,
        ACTOR,
        "J2",
        "TK1",
        "NORTH",
        "chemical_in",
        "2026-03-05",
        10.0,
        window_start="10:00",
        window_end="12:00",
        chemical_code="FECL3",
    )
    assert delivery["chemical_code"] == "FECL3"
    assert [j["code"] for j in tankers.list_jobs(store, on_date="2026-03-05")] == ["J1", "J2"]
    assert len(tankers.list_jobs(store, plant_code="NORTH", status="planned")) == 2


def test_schedule_rejects_over_capacity_and_overlap(store: Store, fleet: None) -> None:
    tankers.schedule_job(
        store,
        ACTOR,
        "J1",
        "TK2",
        "NORTH",
        "liquor_transfer",
        "2026-03-05",
        9.0,
        window_start="06:00",
        window_end="09:00",
    )
    with pytest.raises(DomainError, match="does not fit"):
        tankers.schedule_job(
            store,
            ACTOR,
            "J2",
            "TK2",
            "NORTH",
            "washwater",
            "2026-03-05",
            4.0,
            window_start="09:00",
            window_end="10:00",
        )
    with pytest.raises(DomainError, match="overlaps job J1"):
        tankers.schedule_job(
            store,
            ACTOR,
            "J3",
            "TK2",
            "NORTH",
            "washwater",
            "2026-03-05",
            2.0,
            window_start="08:30",
            window_end="09:30",
        )
    # The same load fits the next day.
    tankers.schedule_job(store, ACTOR, "J4", "TK2", "NORTH", "washwater", "2026-03-06", 4.0)
    assert tankers.get_job(store, "J4")["volume_m3"] == 4.0


def test_schedule_requires_kind_reference(store: Store, fleet: None) -> None:
    with pytest.raises(DomainError, match="must name its batch"):
        tankers.schedule_job(store, ACTOR, "J1", "TK1", "NORTH", "sludge_out", "2026-03-05", 5.0)
    with pytest.raises(DomainError, match="must name its chemical"):
        tankers.schedule_job(store, ACTOR, "J1", "TK1", "NORTH", "chemical_in", "2026-03-05", 5.0)
    with pytest.raises(DomainError):
        tankers.schedule_job(
            store,
            ACTOR,
            "J1",
            "TK1",
            "NORTH",
            "sludge_out",
            "2026-03-05",
            5.0,
            sludge_batch_code="NOPE",
        )
    with pytest.raises(DomainError, match="window_end"):
        tankers.schedule_job(
            store,
            ACTOR,
            "J1",
            "TK1",
            "NORTH",
            "washwater",
            "2026-03-05",
            5.0,
            window_start="10:00",
            window_end="09:00",
        )
    with pytest.raises(DomainError, match="HH:MM"):
        tankers.schedule_job(
            store, ACTOR, "J1", "TK1", "NORTH", "washwater", "2026-03-05", 5.0, window_start="8am"
        )
