"""Refusal and partial-data branches of the process modules."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

from settlepoint import clarifier, filters, primary, return_liquors, sludge_age, thickening
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@contextmanager
def raises_code(code: str) -> Iterator[None]:
    """A refusal is only proven when its stable error code matches."""
    with pytest.raises(DomainError) as caught:
        yield
    assert caught.value.code == code


def test_primary_duplicate_and_out_of_service(store: Store, plant: dict[str, object]) -> None:
    primary.create_tank(store, ACTOR, "P1", "NORTH", "Primary 1", 500.0)
    with raises_code("duplicate"):
        primary.create_tank(store, ACTOR, "P1", "NORTH", "Again", 500.0)
    primary.record_reading(store, ACTOR, "P1", "2026-03-01", 10000.0)
    with raises_code("duplicate"):
        primary.record_reading(store, ACTOR, "P1", "2026-03-01", 10000.0)
    primary.set_status(store, ACTOR, "P1", "out_of_service")
    with raises_code("conflict"):
        primary.record_reading(store, ACTOR, "P1", "2026-03-02", 10000.0)


def test_thickener_duplicate_and_out_of_service(store: Store, plant: dict[str, object]) -> None:
    thickening.create_thickener(store, ACTOR, "T1", "NORTH", "Thickener 1")
    with raises_code("duplicate"):
        thickening.create_thickener(store, ACTOR, "T1", "NORTH", "Again")
    thickening.record_reading(store, ACTOR, "T1", "2026-03-01", 200.0, 1.0)
    with raises_code("duplicate"):
        thickening.record_reading(store, ACTOR, "T1", "2026-03-01", 200.0, 1.0)
    thickening.set_status(store, ACTOR, "T1", "out_of_service")
    with raises_code("conflict"):
        thickening.record_reading(store, ACTOR, "T1", "2026-03-02", 200.0, 1.0)


def test_partial_plans_without_readings(store: Store, plant: dict[str, object]) -> None:
    assert return_liquors.balancing_plan(store, "NORTH", 500.0)["partial"] is True
    assert sludge_age.wasting_plan(store, "NORTH", 12.0)["partial"] is True
    with raises_code("invalid_input"):
        return_liquors.balancing_plan(store, "NORTH", 500.0, return_hours=25.0)


def test_unmeasured_return_strength_is_flagged(store: Store, plant: dict[str, object]) -> None:
    day = return_liquors.record_reading(
        store, ACTOR, "NORTH", "2026-03-01", centrate_flow_m3d=100.0
    )
    assert "return_strength_unmeasured" in day["problems"]
    assert day["performing"] is False


def test_clarifier_duplicate_and_out_of_service(store: Store, plant: dict[str, object]) -> None:
    clarifier.create_clarifier(store, ACTOR, "C1", "NORTH", "Clarifier 1", 800.0)
    with raises_code("duplicate"):
        clarifier.create_clarifier(store, ACTOR, "C1", "NORTH", "Again", 800.0)
    clarifier.record_reading(store, ACTOR, "C1", "2026-03-01", 12000.0, 3000.0)
    with raises_code("duplicate"):
        clarifier.record_reading(store, ACTOR, "C1", "2026-03-01", 12000.0, 3000.0)
    clarifier.set_status(store, ACTOR, "C1", "out_of_service")
    with raises_code("conflict"):
        clarifier.record_reading(store, ACTOR, "C1", "2026-03-02", 12000.0, 3000.0)


def test_filter_duplicate_and_out_of_service(store: Store, plant: dict[str, object]) -> None:
    filters.create_filter(store, ACTOR, "F1", "NORTH", "Filter 1", 100.0)
    with raises_code("duplicate"):
        filters.create_filter(store, ACTOR, "F1", "NORTH", "Again", 100.0)
    filters.record_reading(store, ACTOR, "F1", "2026-03-01", 8000.0)
    with raises_code("duplicate"):
        filters.record_reading(store, ACTOR, "F1", "2026-03-01", 8000.0)
    filters.set_status(store, ACTOR, "F1", "out_of_service")
    with raises_code("conflict"):
        filters.record_reading(store, ACTOR, "F1", "2026-03-02", 8000.0)
