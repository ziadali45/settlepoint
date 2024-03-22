"""Shared registry creation: plant check, duplicate refusal, audit."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import entities
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _get_chemical(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("chemicals", "chemical", code)


def _get_trap(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("grease_traps", "grease trap", code)


def test_create_entity_stamps_and_audits(store: Store) -> None:
    row = entities.create_entity(
        store,
        ACTOR,
        "chemicals",
        "chemical",
        "chemical",
        "ferric",
        {"name": "Ferric chloride", "unit": "kg"},
        _get_chemical,
        audit_detail="kg",
    )
    assert row["code"] == "FERRIC"
    assert row["name"] == "Ferric chloride"
    assert row["created_at"]
    audit = store.query_all("SELECT * FROM audit_log WHERE entity = 'chemical'")
    assert len(audit) == 1
    assert audit[0]["action"] == "create"
    assert audit[0]["detail"] == "kg"


def test_create_entity_refuses_duplicate_and_blank_actor(store: Store) -> None:
    values = {"name": "Ferric chloride", "unit": "kg"}
    entities.create_entity(
        store, ACTOR, "chemicals", "chemical", "chemical", "FERRIC", values, _get_chemical
    )
    with pytest.raises(DomainError) as excinfo:
        entities.create_entity(
            store, ACTOR, "chemicals", "chemical", "chemical", "FERRIC", values, _get_chemical
        )
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError) as blank:
        entities.create_entity(
            store, "  ", "chemicals", "chemical", "chemical", "ALUM", values, _get_chemical
        )
    assert blank.value.code == "actor_required"
    assert store.query_one("SELECT COUNT(*) AS n FROM chemicals") == {"n": 1}


def test_create_plant_entity_checks_plant_first(store: Store, plant: dict[str, object]) -> None:
    values = {"premises": "Cafe", "trap_capacity_litres": 500.0, "status": "in_service"}
    with pytest.raises(DomainError) as missing:
        entities.create_plant_entity(
            store,
            ACTOR,
            "grease_traps",
            "grease trap",
            "grease_trap",
            "TRAP1",
            "NOWHERE",
            values,
            _get_trap,
        )
    assert missing.value.code == "not_found"
    row = entities.create_plant_entity(
        store,
        ACTOR,
        "grease_traps",
        "grease trap",
        "grease_trap",
        "trap1",
        "north",
        values,
        _get_trap,
    )
    assert row["plant_code"] == "NORTH"
    assert row["code"] == "TRAP1"
    audit = store.query_all("SELECT * FROM audit_log WHERE entity = 'grease_trap'")
    assert audit[0]["detail"] == "NORTH"


def test_insert_row_refuses_unknown_table_and_column(store: Store) -> None:
    with pytest.raises(DomainError) as table:
        store.insert_row("chemicals; DROP TABLE plants", {"code": "X"})
    assert table.value.code == "schema_error"
    with pytest.raises(DomainError) as column:
        store.insert_row("chemicals", {"code) VALUES (1); --": "X"})
    assert column.value.code == "schema_error"
    assert store.query_one("SELECT COUNT(*) AS n FROM chemicals") == {"n": 0}


def test_verdict_fields_pairs_problems_with_boolean() -> None:
    assert entities.verdict_fields([]) == {"problems": [], "compliant": True}
    assert entities.verdict_fields(["low dose"], "performing") == {
        "problems": ["low dose"],
        "performing": False,
    }
