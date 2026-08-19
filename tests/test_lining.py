"""Lining delivery: QA-gated acceptance, metres and budget."""

from __future__ import annotations

import pytest

from settlepoint import lining, lining_runs, network, network_assets
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def project(store: Store, plant: dict[str, object]) -> Store:
    network.create_catchment(store, ACTOR, "C1", "NORTH", "North catchment", 120.0, 8000)
    network_assets.create_manhole(store, ACTOR, "MH1", "C1", 3.0, 100.0, 97.0)
    network_assets.create_manhole(store, ACTOR, "MH2", "C1", 3.2, 99.0, 95.8)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 450, 120.0, "clay")
    lining.create_project(store, ACTOR, "LP1", "NORTH", "High Street rehab", budget="50000")
    lining_runs.add_run(store, ACTOR, "RUN1", "LP1", "P1", "cipp", 120.0, 420, cost="36000")
    return store


def test_run_cannot_exceed_pipe(project: Store) -> None:
    with pytest.raises(DomainError):
        lining_runs.add_run(project, ACTOR, "RUN2", "LP1", "P1", "cipp", 200.0, 420)
    with pytest.raises(DomainError):
        lining_runs.add_run(project, ACTOR, "RUN3", "LP1", "P1", "cipp", 100.0, 600)


def test_acceptance_needs_passing_qa(project: Store) -> None:
    lining_runs.advance_run(project, ACTOR, "RUN1", "installed", on_date="2026-03-02")
    lining_runs.advance_run(project, ACTOR, "RUN1", "cured", on_date="2026-03-03")
    lining_runs.advance_run(project, ACTOR, "RUN1", "tested")
    with pytest.raises(DomainError):
        lining_runs.advance_run(project, ACTOR, "RUN1", "accepted")
    lining_runs.record_qa_test(project, ACTOR, "QA1", "RUN1", "2026-03-04", "cctv", "fail")
    with pytest.raises(DomainError):
        lining_runs.advance_run(project, ACTOR, "RUN1", "accepted")
    lining_runs.record_qa_test(project, ACTOR, "QA2", "RUN1", "2026-03-05", "cctv", "pass")
    accepted = lining_runs.advance_run(project, ACTOR, "RUN1", "accepted")
    assert accepted["status"] == "accepted"
    assert accepted["cost_per_metre"] == "300.00"


def test_project_completion_blocked_by_open_runs(project: Store) -> None:
    lining.set_project_status(project, ACTOR, "LP1", "in_progress")
    with pytest.raises(DomainError):
        lining.set_project_status(project, ACTOR, "LP1", "complete")


def test_summary_and_forecast(project: Store) -> None:
    summary = lining.project_summary(project, "LP1")
    assert summary["planned_metres"] == pytest.approx(120.0)
    assert summary["accepted_pct"] == pytest.approx(0.0)
    assert summary["budget_used_pct"] == pytest.approx(72.0)
    assert summary["over_budget"] is False
    forecast = lining.delivery_forecast(project, "LP1", 40.0)
    assert forecast["weeks_to_finish"] == pytest.approx(3.0)
    rehab = lining.rehab_summary(project, "NORTH")
    assert rehab["projects"] == 1
    assert rehab["planned_metres"] == pytest.approx(120.0)
