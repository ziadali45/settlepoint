"""Lab turnaround SLAs: policy snapshots, breaches and reporting."""

from __future__ import annotations

import pytest

from settlepoint import lab_sla, lab_sla_reports, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def lab(store: Store, plant: dict[str, object]) -> Store:
    lab_sla.create_policy(
        store, ACTOR, "P-ROUTINE", "NORTH", "Routine", "routine", 48.0, "2026-01-01"
    )
    lab_sla.create_policy(store, ACTOR, "P-URGENT", "NORTH", "Urgent", "urgent", 8.0, "2026-01-01")
    lab_sla.create_policy(
        store, ACTOR, "P-ROUTINE-2", "NORTH", "Routine v2", "routine", 24.0, "2026-02-01"
    )
    return store


def _reported(
    store: Store,
    code: str,
    priority: str,
    parameter: str,
    received: str,
    started: str,
    reported: str,
) -> dict[str, object]:
    lab_sla.receive_job(store, ACTOR, code, "NORTH", f"S-{code}", parameter, priority, received)
    lab_sla.start_job(store, ACTOR, code, started, "sam")
    return lab_sla.report_job(store, ACTOR, code, reported)


def test_policy_in_force_and_due_snapshot(lab: Store) -> None:
    assert lab_sla.policy_in_force(lab, "NORTH", "routine", "2026-01-15")["code"] == "P-ROUTINE"  # type: ignore[index]
    assert lab_sla.policy_in_force(lab, "NORTH", "routine", "2026-02-15")["code"] == "P-ROUTINE-2"  # type: ignore[index]
    assert lab_sla.policy_in_force(lab, "NORTH", "critical", "2026-02-15") is None
    january = lab_sla.receive_job(
        lab, ACTOR, "J1", "NORTH", "S1", "bod5", "routine", "2026-01-10T08:00:00Z"
    )
    assert january["due_at"] == "2026-01-12T08:00:00Z"
    assert january["turnaround_hours"] == 48.0
    february = lab_sla.receive_job(
        lab, ACTOR, "J2", "NORTH", "S2", "bod5", "routine", "2026-02-10T08:00:00Z"
    )
    assert february["due_at"] == "2026-02-11T08:00:00Z"
    assert february["policy_code"] == "P-ROUTINE-2"
    assert [p["code"] for p in lab_sla.list_policies(lab, "NORTH", "routine")] == [
        "P-ROUTINE",
        "P-ROUTINE-2",
    ]


def test_receive_without_policy_and_actor_rules(lab: Store) -> None:
    with pytest.raises(DomainError):
        lab_sla.receive_job(
            lab, ACTOR, "J1", "NORTH", "S1", "bod5", "critical", "2026-01-10T08:00:00Z"
        )
    with pytest.raises(DomainError):
        lab_sla.receive_job(
            lab, None, "J1", "NORTH", "S1", "bod5", "routine", "2026-01-10T08:00:00Z"
        )
    with pytest.raises(DomainError):
        lab_sla.create_policy(lab, ACTOR, "P-URGENT", "NORTH", "Dup", "urgent", 4.0, "2026-03-01")


def test_transitions_and_breach_maths(lab: Store) -> None:
    lab_sla.receive_job(
        lab, ACTOR, "J1", "NORTH", "S1", "ammonia_n", "urgent", "2026-01-10T08:00:00Z"
    )
    with pytest.raises(DomainError):
        lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T10:00:00Z")
    started = lab_sla.start_job(lab, ACTOR, "J1", "2026-01-10T09:00:00Z", "sam")
    assert started["analyst"] == "sam"
    with pytest.raises(DomainError):
        lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T08:30:00Z")
    reported = lab_sla.report_job(lab, ACTOR, "J1", "2026-01-10T20:00:00Z")
    assert reported["elapsed_hours"] == 12.0
    assert reported["remaining_hours"] == -4.0
    assert reported["overdue_hours"] == 4.0
    assert reported["breach"] is True
    assert reported["on_time"] is False
    with pytest.raises(DomainError):
        lab_sla.cancel_job(lab, ACTOR, "J1", "2026-01-11T08:00:00Z")
    lab_sla.receive_job(lab, ACTOR, "J2", "NORTH", "S2", "cod", "routine", "2026-01-10T08:00:00Z")
    cancelled = lab_sla.cancel_job(lab, ACTOR, "J2", "2026-01-13T08:00:00Z")
    assert cancelled["status"] == "cancelled"
    assert cancelled["breach"] is False
    assert cancelled["on_time"] is None


def _seed_cohort(lab: Store) -> None:
    _reported(
        lab,
        "J1",
        "routine",
        "bod5",
        "2026-01-10T08:00:00Z",
        "2026-01-10T10:00:00Z",
        "2026-01-11T08:00:00Z",
    )
    _reported(
        lab,
        "J2",
        "urgent",
        "ammonia_n",
        "2026-01-10T08:00:00Z",
        "2026-01-10T09:00:00Z",
        "2026-01-10T20:00:00Z",
    )
    _reported(
        lab,
        "J3",
        "routine",
        "cod",
        "2026-02-10T08:00:00Z",
        "2026-02-10T09:00:00Z",
        "2026-02-10T20:00:00Z",
    )
    lab_sla.receive_job(lab, ACTOR, "J4", "NORTH", "S4", "tss", "routine", "2026-03-01T08:00:00Z")
    lab_sla.receive_job(lab, ACTOR, "J5", "NORTH", "S5", "ph", "urgent", "2026-03-04T08:00:00Z")


def test_summary_and_trend_exact(lab: Store) -> None:
    _seed_cohort(lab)
    summary = lab_sla_reports.sla_summary(lab, "NORTH")
    assert summary["jobs"] == 5
    assert summary["reported"] == 3
    assert summary["open_jobs"] == 2
    assert summary["on_time"] == 2
    assert summary["breaches"] == 1
    assert summary["on_time_pct"] == 66.7
    assert summary["mean_turnaround_hours"] == 16.0
    assert summary["median_turnaround_hours"] == 12.0
    assert summary["breaches_by_priority"] == {"urgent": 1}
    assert summary["breaches_by_parameter"] == {"ammonia_n": 1}
    assert summary["partial"] is False
    trend = lab_sla_reports.sla_trend(lab, "NORTH")
    assert trend["months"] == [
        {
            "month": "2026-01",
            "reported": 2,
            "on_time": 1,
            "on_time_pct": 50.0,
            "mean_turnaround_hours": 18.0,
        },
        {
            "month": "2026-02",
            "reported": 1,
            "on_time": 1,
            "on_time_pct": 100.0,
            "mean_turnaround_hours": 12.0,
        },
    ]


def test_backlog_forecast_and_filters(lab: Store) -> None:
    _seed_cohort(lab)
    backlog = lab_sla_reports.backlog(lab, "NORTH", "2026-03-04T12:00:00Z")
    assert backlog["open_jobs"] == 2
    assert backlog["overdue"] == 1
    assert backlog["age_buckets"] == {"under_1d": 1, "1_to_3d": 0, "3_to_7d": 1, "over_7d": 0}
    assert backlog["by_priority"] == {"routine": 1, "urgent": 1}
    assert backlog["oldest_job"] == "J4"
    assert backlog["oldest_age_hours"] == 76.0
    forecast = lab_sla_reports.breach_forecast(lab, "NORTH", "2026-03-04T12:00:00Z", 24.0)
    assert [item["code"] for item in forecast["at_risk"]] == ["J4", "J5"]
    assert [item["remaining_hours"] for item in forecast["at_risk"]] == [-52.0, 4.0]
    assert [item["risk"] for item in forecast["at_risk"]] == ["high", "high"]
    assert forecast["overdue"] == 1
    assert forecast["high_risk"] == 2
    open_jobs = lab_sla.list_jobs(lab, "NORTH", "received", as_of="2026-03-04T12:00:00Z")
    assert [job["code"] for job in open_jobs] == ["J4", "J5"]
    verdict = lab_sla.job_verdict(lab, "J5", "2026-03-04T12:00:00Z")
    assert verdict["elapsed_hours"] == 4.0
    assert verdict["remaining_hours"] == 4.0
    assert verdict["breach"] is False
    assert verdict["partial"] is True


def test_compare_plants_ranks_on_time(lab: Store) -> None:
    plants.create_plant(lab, ACTOR, "SOUTH", "South Works", 30000.0)
    lab_sla.create_policy(lab, ACTOR, "P-SOUTH", "SOUTH", "Routine", "routine", 48.0, "2026-01-01")
    _reported(
        lab,
        "J1",
        "urgent",
        "ammonia_n",
        "2026-01-10T08:00:00Z",
        "2026-01-10T09:00:00Z",
        "2026-01-10T20:00:00Z",
    )
    lab_sla.receive_job(lab, ACTOR, "J2", "SOUTH", "S2", "bod5", "routine", "2026-01-10T08:00:00Z")
    lab_sla.start_job(lab, ACTOR, "J2", "2026-01-10T09:00:00Z", "sam")
    lab_sla.report_job(lab, ACTOR, "J2", "2026-01-11T08:00:00Z")
    compared = lab_sla_reports.compare_plants(lab, "2026-01-01", "2026-01-31")
    assert [row["plant_code"] for row in compared["plants"]] == ["SOUTH", "NORTH"]
    assert compared["plants"][0]["on_time_pct"] == 100.0
    assert compared["plants"][1]["on_time_pct"] == 0.0
    assert compared["best_on_time"] == "SOUTH"
    assert compared["partial"] is False
