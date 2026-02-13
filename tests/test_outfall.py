"""Outfall register, consent floors and diffuser inspections."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import outfall
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]


def seed_outfall(store: Store, code: str = "OF1", plant_code: str = "NORTH") -> Row:
    return outfall.create_outfall(
        store,
        ACTOR,
        code,
        plant_code,
        "North Sea outfall",
        "North Sea",
        "sea",
        "EPR/2026/001",
        40,
        150.0,
        18.0,
        100.0,
        outfall_offshore_length_m=1200.0,
        outfall_min_port_availability_pct=80.0,
        outfall_inspection_interval_days=180,
    )


def seed_inspection(
    store: Store,
    code: str = "INSP1",
    inspected_on: str = "2026-03-01",
    ports_inspected: int = 40,
    ports_blocked: int = 4,
    **extra: Any,
) -> Row:
    return outfall.create_inspection(
        store,
        ACTOR,
        code,
        "OF1",
        inspected_on,
        "rov",
        "Dive Co",
        ports_inspected,
        ports_blocked,
        **extra,
    )


def test_outfall_register_and_consent(store: Store, plant: dict[str, object]) -> None:
    created = seed_outfall(store)
    assert created["status"] == "active"
    assert created["diffuser_ports"] == 40
    assert created["min_dilution_factor"] == 100.0
    assert created["inspections"] == 0
    assert created["latest_inspection_code"] is None
    assert [row["code"] for row in outfall.list_outfalls(store, "NORTH", "active")] == ["OF1"]
    with pytest.raises(DomainError) as exc:
        seed_outfall(store)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store, None, "OF2", "NORTH", "X", "Sea", "sea", "C1", 10, 100.0, 5.0, 50.0
        )
    assert exc.value.code == "actor_required"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store, ACTOR, "OF2", "NORTH", "X", "Sea", "ocean", "C1", 0, 100.0, 5.0, 50.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store,
            ACTOR,
            "OF2",
            "NORTH",
            "X",
            "Sea",
            "sea",
            "C1",
            10,
            100.0,
            5.0,
            50.0,
            outfall_min_port_availability_pct=101.0,
        )
    assert exc.value.code == "invalid_input"
    restated = outfall.set_outfall_consent(store, ACTOR, "OF1", "EPR/2026/002", 120.0, 85.0)
    assert restated["consent_ref"] == "EPR/2026/002"
    assert restated["min_dilution_factor"] == 120.0
    assert restated["min_port_availability_pct"] == 85.0
    assert outfall.set_outfall_status(store, ACTOR, "OF1", "standby")["status"] == "standby"
    assert outfall.set_outfall_status(store, ACTOR, "OF1", "active")["status"] == "active"
    outfall.set_outfall_status(store, ACTOR, "OF1", "decommissioned")
    with pytest.raises(DomainError) as exc:
        outfall.set_outfall_consent(store, ACTOR, "OF1", "EPR/3", 100.0, 80.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        seed_inspection(store)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        outfall.set_outfall_status(store, ACTOR, "OF1", "active")
    assert exc.value.code == "invalid_transition"


def test_inspection_availability_coverage_and_problems(
    store: Store, plant: dict[str, object]
) -> None:
    seed_outfall(store)
    full = seed_inspection(store, ports_blocked=4, inspection_ports_damaged=2)
    assert full["available_ports"] == 34
    assert full["port_availability_pct"] == 85.0
    assert full["coverage_pct"] == 100.0
    assert full["availability_margin_points"] == 5.0
    assert full["partial"] is False
    assert full["problems"] == ["damaged_ports"]
    assert full["compliant"] is False
    assert full["plant_code"] == "NORTH"
    partial = seed_inspection(
        store,
        code="INSP2",
        inspected_on="2026-04-01",
        ports_inspected=20,
        ports_blocked=6,
        inspection_max_blockage_pct=75.0,
        inspection_finding="mussel growth",
    )
    assert partial["port_availability_pct"] == 70.0
    assert partial["coverage_pct"] == 50.0
    assert partial["partial"] is True
    assert partial["problems"] == ["port_availability_below_consent", "severe_single_port_blockage"]
    shown = outfall.get_outfall(store, "OF1")
    assert shown["inspections"] == 2
    assert shown["latest_inspection_code"] == "INSP2"
    assert shown["latest_inspected_on"] == "2026-04-01"
    listed = outfall.list_inspections(store, "OF1", None, "2026-03-15", None)
    assert [row["code"] for row in listed] == ["INSP2"]
    assert outfall.get_inspection(store, "INSP1")["port_availability_pct"] == 85.0
