"""Shared list-query shapes: filter expansion and error precedence."""

from __future__ import annotations

import pytest

from settlepoint import fuel, queries
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def tanked(store: Store, plant: dict[str, object]) -> Store:
    fuel.create_tank(
        store, ACTOR, "T1", "NORTH", "Main tank", "diesel", 10000.0, 1000.0, 2000.0, 40.0, 500.0
    )
    fuel.record_reading(store, ACTOR, "R1", "T1", "2026-03-01", 8000.0)
    fuel.record_reading(store, ACTOR, "R2", "T1", "2026-03-05", 1500.0)
    return store


def test_code_dated_rows_filters_and_merges_verdict(tanked: Store) -> None:
    rows = fuel.list_readings(tanked, "t1", "2026-03-02", "2026-03-31")
    assert [row["code"] for row in rows] == ["R2"]
    assert rows[0]["problems"] == ["below_reorder"]
    assert rows[0]["healthy"] is False
    assert [row["code"] for row in fuel.list_readings(tanked)] == ["R1", "R2"]


def test_code_validated_before_date_window(tanked: Store) -> None:
    with pytest.raises(DomainError) as caught:
        fuel.list_readings(tanked, "not a code!", "2026-13-01", None)
    assert caught.value.code == "invalid_input"
    assert caught.value.message.startswith("tank:")
    with pytest.raises(DomainError) as caught:
        fuel.list_readings(tanked, "T1", "2026-03-10", "2026-03-01")
    assert caught.value.code == "invalid_input"
    assert caught.value.message.startswith("until:")


def test_plant_status_rows_validates_status_first(tanked: Store) -> None:
    with pytest.raises(DomainError) as caught:
        queries.plant_status_rows(
            tanked,
            "SELECT * FROM fuel_tanks WHERE (? IS NULL OR plant_code = ?)"
            " AND (? IS NULL OR status = ?)",
            "not a code!",
            "bogus",
            ("in_service",),
        )
    assert caught.value.code == "invalid_input"
    assert caught.value.message.startswith("status:")


def test_code_row_not_found_names_entity(tanked: Store) -> None:
    with pytest.raises(DomainError) as caught:
        queries.code_row(tanked, "SELECT * FROM fuel_tanks WHERE code = ?", "fuel tank", "NOPE")
    assert caught.value.code == "not_found"
    assert caught.value.message == "fuel tank 'NOPE' does not exist"
