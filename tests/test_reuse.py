"""Effluent reuse tiers: limits, assessments, incidents, advice."""

from __future__ import annotations

import pytest

from settlepoint import reuse_incidents, reuse_quality, reuse_reports, reuse_tiers
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed_scheme(store: Store) -> None:
    reuse_tiers.create_tier(store, ACTOR, "IRR1", "NORTH", "Irrigation high", "irrigation", 1)
    reuse_tiers.set_tier_limit(store, ACTOR, "IRR1", "bod5", 10.0)
    reuse_tiers.set_tier_limit(store, ACTOR, "IRR1", "e_coli", 100.0)
    reuse_tiers.set_tier_limit(
        store, ACTOR, "IRR1", "dissolved_oxygen", 5.0, limit_comparator="min"
    )
    reuse_tiers.create_tier(store, ACTOR, "IRR2", "NORTH", "Irrigation standard", "irrigation", 2)
    reuse_tiers.set_tier_limit(store, ACTOR, "IRR2", "bod5", 30.0)
    reuse_tiers.set_tier_limit(store, ACTOR, "IRR2", "e_coli", 1000.0)
    reuse_tiers.set_tier_limit(
        store, ACTOR, "IRR2", "dissolved_oxygen", 2.0, limit_comparator="min"
    )
    reuse_tiers.create_scheme(
        store,
        ACTOR,
        "FARM",
        "NORTH",
        "IRR2",
        "Farm supply",
        "Green Farm",
        500.0,
        scheme_price_per_m3="0.20",
    )


def test_assessment_verdict_worst_and_supply(store: Store, plant: dict[str, object]) -> None:
    _seed_scheme(store)
    result = reuse_quality.record_assessment(
        store,
        ACTOR,
        "A1",
        "FARM",
        "2026-03-01",
        450.0,
        {"bod5": 8.0, "e_coli": 50.0, "dissolved_oxygen": 6.0},
    )
    assert result["verdict"] == "compliant"
    assert result["worst_parameter"] == "dissolved_oxygen"
    assert result["worst_ratio_pct"] == 33.33
    assert result["fulfilment_pct"] == 90.0
    assert result["shortfall_m3"] == 50.0
    assert result["revenue_cents"] == 9000
    assert result["problems"] == ["supply_shortfall"]
    advice = reuse_reports.recommend_tier(store, "FARM")
    assert advice["action"] == "upgrade"
    assert advice["recommended_tier_code"] == "IRR1"
    bad = reuse_quality.record_assessment(
        store,
        ACTOR,
        "A2",
        "FARM",
        "2026-03-02",
        500.0,
        {"bod5": 45.0, "e_coli": 50.0, "dissolved_oxygen": 6.0},
    )
    assert bad["verdict"] == "noncompliant"
    assert bad["failed_parameters"] == ["bod5"]
    assert bad["worst_ratio_pct"] == 150.0
    advice = reuse_reports.recommend_tier(store, "FARM")
    assert advice["action"] == "hold_and_investigate"
    assert advice["partial"] is True
    incomplete = reuse_quality.record_assessment(
        store, ACTOR, "A3", "FARM", "2026-03-03", 500.0, {"bod5": 8.0}
    )
    assert incomplete["verdict"] == "incomplete"
    assert incomplete["unmeasured_parameters"] == ["dissolved_oxygen", "e_coli"]
    summary = reuse_reports.reuse_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["assessments"] == 3
    assert summary["compliance_pct"] == 33.3
    assert summary["supplied_m3"] == 1450.0
    assert summary["revenue"] == "290.00"
    trend = reuse_reports.reuse_trend(store, "NORTH")
    assert trend["months"][0]["compliance_pct"] == 33.3
    assert reuse_quality.get_assessment(store, "A1")["verdict"] == "compliant"
    assert len(reuse_quality.list_assessments(store, "FARM", "compliant")) == 1


def test_incident_hold_and_close(store: Store, plant: dict[str, object]) -> None:
    _seed_scheme(store)
    incident = reuse_incidents.create_incident(
        store,
        ACTOR,
        "I1",
        "FARM",
        "2026-03-05",
        "major",
        "quality",
        "E. coli spike",
        incident_hold_scheme=True,
    )
    assert incident["scheme_held"] is True
    scheme = reuse_tiers.get_scheme(store, "FARM")
    assert scheme["status"] == "on_hold"
    assert "I1" in str(scheme["hold_reason"])
    assert scheme["open_incidents"] == 1
    with pytest.raises(DomainError) as exc:
        reuse_incidents.set_incident_status(store, ACTOR, "I1", "closed")
    assert exc.value.code == "invalid_input"
    reuse_incidents.set_incident_status(store, ACTOR, "I1", "contained")
    closed = reuse_incidents.set_incident_status(
        store,
        ACTOR,
        "I1",
        "closed",
        incident_closed_on="2026-03-07",
        incident_resolution="UV dose restored",
    )
    assert closed["status"] == "closed"
    released = reuse_tiers.set_scheme_status(store, ACTOR, "FARM", "active")
    assert released["hold_reason"] == ""
    assert len(reuse_incidents.list_incidents(store, "FARM", "closed")) == 1


def test_reuse_refusals(store: Store, plant: dict[str, object]) -> None:
    _seed_scheme(store)
    with pytest.raises(DomainError) as exc:
        reuse_tiers.create_tier(store, ACTOR, "IRR3", "NORTH", "Clash", "irrigation", 1)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        reuse_quality.record_assessment(
            store, ACTOR, "A9", "FARM", "2026-03-01", 10.0, {"turbidity": 2.0}
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        reuse_tiers.set_scheme_status(store, ACTOR, "FARM", "on_hold")
    with pytest.raises(DomainError):
        reuse_tiers.set_tier_limit(store, ACTOR, "IRR1", "ph", 15.0)
    tier = reuse_tiers.get_tier(store, "IRR1")
    assert [limit["parameter"] for limit in tier["limits"]] == [
        "bod5",
        "dissolved_oxygen",
        "e_coli",
    ]
    assert len(reuse_tiers.list_tiers(store, "NORTH", "irrigation")) == 2
    assert len(reuse_tiers.list_schemes(store, "NORTH")) == 1
