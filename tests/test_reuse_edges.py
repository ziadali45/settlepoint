"""Reuse edge branches: refusals, holds, recommendations."""

from __future__ import annotations

import pytest

from settlepoint import plants, reuse_incidents, reuse_quality, reuse_reports, reuse_tiers
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_reuse import _seed_scheme

RESULTS = {"bod5": 20.0, "e_coli": 500.0, "dissolved_oxygen": 3.0}


def test_reuse_edges(store: Store, plant: dict[str, object]) -> None:
    _seed_scheme(store)
    assert reuse_quality.judge_result(0.0, 5.0, "min") == {"passed": False, "ratio_pct": None}
    for bad in ({}, {"BOD5": 1.0, "bod5": 2.0}, {"ph": 15.0}):
        with pytest.raises(DomainError):
            reuse_quality.measured_results(bad)
    with pytest.raises(DomainError):
        reuse_quality.get_assessment(store, "NOPE")
    assert reuse_reports.recommend_tier(store, "FARM")["action"] == "assess_first"
    reuse_quality.record_assessment(store, ACTOR, "A1", "FARM", "2026-03-01", 500.0, RESULTS)
    assert reuse_reports.recommend_tier(store, "FARM")["action"] == "stay"
    reuse_tiers.create_scheme(store, ACTOR, "PARK", "NORTH", "IRR1", "Park", "Council", 100.0)
    reuse_quality.record_assessment(store, ACTOR, "A9", "PARK", "2026-03-01", 100.0, RESULTS)
    assert reuse_reports.recommend_tier(store, "PARK")["action"] == "downgrade"
    compared = reuse_reports.compare_reuse(store, "2026-03-01", "2026-03-31")
    assert compared["best_compliance"] == "NORTH"
    reuse_tiers.set_scheme_status(store, ACTOR, "FARM", "on_hold", hold_reason="check")
    held = reuse_quality.record_assessment(store, ACTOR, "A2", "FARM", "2026-03-02", 10.0, RESULTS)
    assert "supply_while_on_hold" in held["problems"]
    incident = reuse_incidents.create_incident(
        store,
        ACTOR,
        "I1",
        "FARM",
        "2026-03-03",
        "minor",
        "supply",
        "Low flow",
        incident_hold_scheme=True,
    )
    assert incident["scheme_held"] is False
    with pytest.raises(DomainError):
        reuse_incidents.create_incident(
            store, ACTOR, "I1", "FARM", "2026-03-03", "minor", "supply", "again"
        )
    with pytest.raises(DomainError):
        reuse_quality.record_assessment(
            store, ACTOR, "A1", "FARM", "2026-03-03", 1.0, {"bod5": 1.0}
        )
    with pytest.raises(DomainError):
        reuse_tiers.create_scheme(store, ACTOR, "FARM", "NORTH", "IRR2", "Again", "Cust", 1.0)
    with pytest.raises(DomainError):
        reuse_incidents.set_incident_status(
            store,
            ACTOR,
            "I1",
            "closed",
            incident_closed_on="2026-03-01",
            incident_resolution="done",
        )
    reuse_tiers.set_scheme_status(store, ACTOR, "FARM", "closed")
    with pytest.raises(DomainError):
        reuse_quality.record_assessment(
            store, ACTOR, "A3", "FARM", "2026-03-04", 1.0, {"bod5": 1.0}
        )
    with pytest.raises(DomainError):
        reuse_incidents.create_incident(
            store, ACTOR, "I2", "FARM", "2026-03-04", "minor", "other", "late"
        )


def test_tier_scheme_edges(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    reuse_tiers.create_tier(store, ACTOR, "T1", "NORTH", "Tier", "amenity", 1)
    with pytest.raises(DomainError):
        reuse_tiers.create_tier(store, ACTOR, "T1", "NORTH", "Again", "amenity", 2)
    with pytest.raises(DomainError):
        reuse_tiers.create_scheme(store, ACTOR, "S1", "SOUTH", "T1", "Scheme", "Cust", 10.0)
    reuse_tiers.create_scheme(store, ACTOR, "S1", "NORTH", "T1", "Scheme", "Cust", 10.0)
    with pytest.raises(DomainError):
        reuse_quality.record_assessment(store, ACTOR, "A1", "S1", "2026-03-01", 1.0, {"bod5": 1.0})
    reuse_tiers.set_tier_status(store, ACTOR, "T1", "retired")
    with pytest.raises(DomainError):
        reuse_tiers.set_tier_limit(store, ACTOR, "T1", "bod5", 10.0)
    with pytest.raises(DomainError):
        reuse_tiers.create_scheme(store, ACTOR, "S2", "NORTH", "T1", "Scheme", "Cust", 10.0)
