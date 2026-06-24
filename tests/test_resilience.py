"""Asset resilience: risk matrix, exposure, options, plans, reports."""

from __future__ import annotations

import pytest

from settlepoint import assets, resilience, resilience_options, resilience_plans
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    assets.create_asset(
        store, ACTOR, "PUMP1", "NORTH", "Inlet pump", "pump", criticality="critical"
    )
    assets.create_asset(store, ACTOR, "BLOW1", "NORTH", "Blower", "blower")
    return store


def test_risk_matrix_bands_and_residual() -> None:
    assert [resilience.risk_band(score) for score in (1, 4, 5, 9, 10, 16, 17, 25)] == [
        "low",
        "low",
        "moderate",
        "moderate",
        "high",
        "high",
        "extreme",
        "extreme",
    ]
    assert resilience.residual_score(20, 50.0) == 10.0
    assert resilience.residual_score(15, 33.33) == 10.0
    assert resilience.residual_score(25, 100.0) == 0.0


def test_assessment_supersedes_scope_and_validates(seeded: Store) -> None:
    first = resilience.create_assessment(
        seeded,
        ACTOR,
        "RA1",
        "NORTH",
        "2026-01-10",
        5,
        4,
        asset_code="PUMP1",
        basis="single point of failure",
    )
    assert (first["risk_score"], first["risk_band"], first["status"]) == (20, "extreme", "current")
    second = resilience.create_assessment(
        seeded, ACTOR, "RA2", "NORTH", "2026-06-10", 5, 3, asset_code="PUMP1"
    )
    assert second["risk_score"] == 15
    assert resilience.get_assessment(seeded, "RA1")["status"] == "superseded"
    current = resilience.list_assessments(seeded, "NORTH", status="current")
    assert [row["code"] for row in current] == ["RA2"]
    plant_level = resilience.create_assessment(seeded, ACTOR, "RA3", "NORTH", "2026-06-11", 2, 2)
    assert plant_level["asset_code"] is None
    assert resilience.get_assessment(seeded, "RA2")["status"] == "current"
    with pytest.raises(DomainError) as exc:
        resilience.create_assessment(seeded, ACTOR, "RA4", "NORTH", "2026-06-12", 6, 1)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        resilience.create_assessment(
            seeded, ACTOR, "RA5", "NORTH", "2026-06-12", 3, 3, asset_code="GHOST"
        )


def test_exposure_upsert_scope(seeded: Store) -> None:
    row = resilience.set_exposure(
        seeded, ACTOR, "EX1", "NORTH", "flood", "2050", 4, "2026-01-15", asset_code="PUMP1"
    )
    assert row["level_label"] == "high"
    again = resilience.set_exposure(
        seeded, ACTOR, "EX2", "NORTH", "flood", "2050", 5, "2026-07-15", asset_code="PUMP1"
    )
    assert again["code"] == "EX1"
    assert again["exposure_level"] == 5
    resilience.set_exposure(seeded, ACTOR, "EX3", "NORTH", "heat", "current", 3, "2026-01-15")
    listed = resilience.list_exposures(seeded, "NORTH", min_level=4)
    assert [item["code"] for item in listed] == ["EX1"]
    with pytest.raises(DomainError):
        resilience.set_exposure(seeded, ACTOR, "EX1", "NORTH", "drought", "2050", 2, "2026-01-15")


def test_option_residual_costing_and_lifecycle(seeded: Store) -> None:
    resilience.create_assessment(
        seeded, ACTOR, "RA1", "NORTH", "2026-01-10", 5, 4, asset_code="PUMP1"
    )
    option = resilience_options.create_option(
        seeded, ACTOR, "OP1", "RA1", "Flood wall", "barrier", "120000.00", 60.0
    )
    assert option["cost_cents"] == 12_000_000
    assert option["residual_score"] == 8.0
    assert option["residual_band"] == "moderate"
    assert option["risk_points_reduced"] == 12.0
    assert option["cost_cents_per_point"] == 1_000_000
    with pytest.raises(DomainError) as exc:
        resilience_options.set_option_status(
            seeded, ACTOR, "OP1", "implemented", implemented_on="2026-09-01"
        )
    assert exc.value.code == "invalid_transition"
    resilience_options.set_option_status(seeded, ACTOR, "OP1", "approved")
    resilience_options.set_option_status(seeded, ACTOR, "OP1", "funded")
    with pytest.raises(DomainError):
        resilience_options.set_option_status(seeded, ACTOR, "OP1", "implemented")
    done = resilience_options.set_option_status(
        seeded, ACTOR, "OP1", "implemented", implemented_on="2026-09-01"
    )
    assert done["implemented_on"] == "2026-09-01"
    assert resilience.get_assessment(seeded, "RA1")["implemented_options"] == 1


def test_plan_actions_budget_and_overdue(seeded: Store) -> None:
    resilience.create_assessment(seeded, ACTOR, "RA1", "NORTH", "2026-01-10", 4, 4)
    resilience_options.create_option(
        seeded, ACTOR, "OP1", "RA1", "Raise MCC", "raise", "50000", 50.0
    )
    plan = resilience_plans.create_plan(
        seeded, ACTOR, "PL1", "NORTH", "Climate plan", 2030, budget="80000"
    )
    assert plan["headroom_cents"] == 8_000_000
    action = resilience_plans.add_action(
        seeded, ACTOR, "AC1", "PL1", "Raise MCC", 1, "2026-03-01", option_code="OP1", owner="sam"
    )
    assert action["cost_cents"] == 5_000_000
    resilience_plans.add_action(
        seeded, ACTOR, "AC2", "PL1", "Survey", 2, "2027-01-01", cost="1000.50"
    )
    listed = resilience_plans.list_actions(seeded, "PL1", as_of="2026-06-01")
    assert [item["code"] for item in listed] == ["AC1", "AC2"]
    assert listed[0]["overdue"] is True
    assert listed[1]["overdue"] is False
    assert resilience_plans.get_plan(seeded, "PL1")["committed_cents"] == 5_100_050
    resilience_plans.set_plan_status(seeded, ACTOR, "PL1", "active")
    with pytest.raises(DomainError):
        resilience_plans.set_plan_status(seeded, ACTOR, "PL1", "completed")
    resilience_plans.set_action_status(seeded, ACTOR, "AC1", "done", completed_on="2026-06-02")
    resilience_plans.set_action_status(seeded, ACTOR, "AC2", "deferred")
    completed = resilience_plans.set_plan_status(seeded, ACTOR, "PL1", "completed")
    assert completed["completion_pct"] == 50.0


def test_summary_trend_compare(seeded: Store) -> None:
    from settlepoint import plants, resilience_reports

    plants.create_plant(seeded, ACTOR, "SOUTH", "South Works", 10000.0)
    resilience.create_assessment(
        seeded, ACTOR, "RA1", "NORTH", "2026-01-10", 5, 4, asset_code="PUMP1"
    )
    resilience.create_assessment(seeded, ACTOR, "RA2", "NORTH", "2026-02-10", 3, 3)
    resilience.create_assessment(seeded, ACTOR, "RA3", "SOUTH", "2026-01-20", 2, 2)
    resilience.set_exposure(seeded, ACTOR, "EX1", "NORTH", "flood", "2050", 5, "2026-01-15")
    resilience.set_exposure(seeded, ACTOR, "EX2", "NORTH", "heat", "2050", 3, "2026-01-15")
    for code, pct, cost in (("OP1", 50.0, "10000"), ("OP2", 20.0, "4000")):
        resilience_options.create_option(seeded, ACTOR, code, "RA1", code, "barrier", cost, pct)
        resilience_options.set_option_status(seeded, ACTOR, code, "approved")
        resilience_options.set_option_status(seeded, ACTOR, code, "funded")
        resilience_options.set_option_status(
            seeded, ACTOR, code, "implemented", implemented_on="2026-03-01"
        )
    summary = resilience_reports.resilience_summary(seeded, "NORTH", "2026-01-01", "2026-12-31")
    assert summary["current_assessments"] == 2
    assert summary["avg_risk_score"] == 14.5
    assert summary["extreme_assessments"] == 1
    # RA1 residual 20 * 0.5 * 0.8 = 8.0; RA2 residual 9.0; mean 8.5.
    assert summary["avg_residual_score"] == 8.5
    assert summary["top_risks"][0]["residual_score"] == 8.0
    assert summary["implemented_cost_cents"] == 1_400_000
    assert {row["hazard"]: row["max_level"] for row in summary["hazards"]} == {
        "flood": 5,
        "heat": 3,
    }
    assert summary["partial"] is False
    trend = resilience_reports.resilience_trend(seeded, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-01", "2026-02"]
    assert trend["months"][0]["avg_risk_score"] == 20.0
    assert trend["worst_month"] == "2026-01"
    compared = resilience_reports.compare_resilience(seeded, "2026-01-01", "2026-12-31")
    assert compared["lowest_residual_risk"] == "SOUTH"
    assert compared["plants"][0]["avg_residual_score"] == 4.0
    empty = resilience_reports.resilience_summary(seeded, "SOUTH", "2025-01-01", "2025-12-31")
    assert empty["assessments_in_period"] == 0
