"""Dosing targets and flow-proportional checks."""

from __future__ import annotations

import pytest

from settlepoint import billing, chemicals, dosing, specs
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_dosing_check_flags_overdose(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric chloride", "kg")
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 5000.0)
    dosing.set_dosing_target(store, ACTOR, "NORTH", "FECL3", 10.0, tolerance_pct=10.0)
    today = specs.now_utc().date().isoformat()
    billing.record_flow(store, ACTOR, "NORTH", today, 40000.0, 0.0)
    # Expected: 40000 m3 * 10 mg/L / 1000 = 400 kg. Dose 600 kg (+50%).
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FECL3", 600.0)
    result = dosing.dosing_check(store, "NORTH", "FECL3", today, today)
    assert result["days"][0]["expected_kg"] == 400.0
    assert result["days"][0]["variance_pct"] == 50.0
    assert result["days"][0]["breach"] is True
    assert result["breach_days"] == 1


def test_dosing_target_upsert_and_missing(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "NAOH", "Caustic soda", "kg")
    dosing.set_dosing_target(store, ACTOR, "NORTH", "NAOH", 5.0)
    updated = dosing.set_dosing_target(store, ACTOR, "NORTH", "NAOH", 6.0, tolerance_pct=5.0)
    assert updated["target_mg_per_l"] == 6.0
    assert len(dosing.list_dosing_targets(store, "NORTH")) == 1
    with pytest.raises(DomainError) as exc:
        dosing.get_dosing_target(store, "NORTH", "FECL3")
    assert exc.value.code == "not_found"
