"""Training: pass expiry, duplicate refusal and the matrix."""

from __future__ import annotations

import pytest

from settlepoint import people, training, training_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    people.create_operator(store, ACTOR, "OP1", "Olive One", "operator")
    people.create_operator(store, ACTOR, "OP2", "Sam Senior", "senior")
    people.create_operator(store, ACTOR, "OP3", "Tess Trainee", "trainee")
    training.create_course(
        store, ACTOR, "SAFE", "Site safety", "safety", 4.0, 12, required_for_role="all"
    )
    training.create_course(
        store, ACTOR, "PROC", "Process control", "process", 8.0, 24, required_for_role="operator"
    )
    training.create_course(store, ACTOR, "CLAMP", "Refresher", "other", 1.0, 1)
    # OP1 passes SAFE; OP2 fails then passes at exactly the mark;
    # OP3 passes the one-month course on a month-end day.
    training.enrol(store, ACTOR, "E1", "SAFE", "OP1", "2026-01-05")
    training.record_attendance(store, ACTOR, "E1", "2026-01-31", 80.0)
    training.enrol(store, ACTOR, "E2", "SAFE", "OP2", "2026-01-05")
    training.record_attendance(store, ACTOR, "E2", "2026-01-20", 65.0)
    training.enrol(store, ACTOR, "E3", "SAFE", "OP2", "2026-02-01")
    training.record_attendance(store, ACTOR, "E3", "2026-02-15", 70.0)
    training.enrol(store, ACTOR, "E4", "CLAMP", "OP3", "2026-01-10")
    training.record_attendance(store, ACTOR, "E4", "2026-01-31", 90.0)
    # OP1 attends PROC without a score: no expiry, still a gap.
    training.enrol(store, ACTOR, "E5", "PROC", "OP1", "2026-02-01")
    training.record_attendance(store, ACTOR, "E5", "2026-02-10")
    people.create_shift(
        store, ACTOR, "SH1", "NORTH", "OP1", "2026-03-01T06:00:00Z", "2026-03-01T14:00:00Z"
    )
    return store


def test_pass_expiry_and_month_end_clamp(seeded: Store) -> None:
    assert training.get_enrolment(seeded, "E1")["expires_on"] == "2027-01-31"
    assert training.get_enrolment(seeded, "E3")["status"] == "passed"
    assert training.get_enrolment(seeded, "E3")["expires_on"] == "2027-02-15"
    assert training.get_enrolment(seeded, "E4")["expires_on"] == "2026-02-28"
    failed = training.get_enrolment(seeded, "E2")
    assert failed["status"] == "failed" and failed["expires_on"] is None
    attended = training.get_enrolment(seeded, "E5")
    assert attended["status"] == "attended" and attended["expires_on"] is None


def test_live_enrolment_refuses_duplicate(seeded: Store) -> None:
    with pytest.raises(DomainError):
        training.enrol(seeded, ACTOR, "E6", "SAFE", "OP1", "2026-06-01")
    with pytest.raises(DomainError):
        training.enrol(seeded, ACTOR, "E6", "PROC", "OP1", "2026-06-01")
    # After the pass lapses a refresher booking is allowed again.
    again = training.enrol(seeded, ACTOR, "E6", "SAFE", "OP1", "2027-02-01")
    assert again["status"] == "booked"


def test_cancel_and_invalid_records(seeded: Store) -> None:
    training.enrol(seeded, ACTOR, "E7", "PROC", "OP3", "2026-03-01")
    assert training.cancel_enrolment(seeded, ACTOR, "E7")["status"] == "cancelled"
    with pytest.raises(DomainError):
        training.cancel_enrolment(seeded, ACTOR, "E7")
    with pytest.raises(DomainError):
        training.record_attendance(seeded, ACTOR, "E7", "2026-03-02", 90.0)
    training.enrol(seeded, ACTOR, "E8", "PROC", "OP3", "2026-03-05")
    with pytest.raises(DomainError):
        training.record_attendance(seeded, ACTOR, "E8", "2026-03-01", 90.0)
    with pytest.raises(DomainError):
        training.record_attendance(seeded, ACTOR, "E8", "2026-03-06", 101.0)
    with pytest.raises(DomainError):
        training.create_course(seeded, None, "X1", "No actor", "safety", 1.0, 12)
    with pytest.raises(DomainError):
        training.create_course(seeded, ACTOR, "X1", "Bad kind", "magic", 1.0, 12)


def test_matrix_gaps_by_role_and_plant(seeded: Store) -> None:
    matrix = training_reports.competency_matrix(seeded, as_of="2026-03-01")
    assert matrix["required_pairs"] == 4
    assert (matrix["current"], matrix["expired"], matrix["missing"]) == (2, 0, 2)
    assert matrix["gaps"] == 2
    assert matrix["coverage_pct"] == 50.0
    assert matrix["partial"] is False
    senior = training_reports.competency_matrix(seeded, role="senior", as_of="2026-03-01")
    assert [row["operator_code"] for row in senior["operators"]] == ["OP2"]
    assert senior["coverage_pct"] == 100.0 and senior["gaps"] == 0
    north = training_reports.competency_matrix(seeded, plant_code="NORTH", as_of="2026-03-01")
    assert [row["operator_code"] for row in north["operators"]] == ["OP1"]
    assert north["operators"][0]["gaps"] == 1
    later = training_reports.competency_matrix(seeded, as_of="2027-03-01")
    assert (later["current"], later["expired"], later["missing"]) == (0, 2, 2)


def test_expiring_summary_transcript_forecast(seeded: Store) -> None:
    expiring = training_reports.expiring_soon(seeded, within_days=90, as_of="2027-02-01")
    assert [row["code"] for row in expiring["expiring"]] == ["E4", "E1", "E3"]
    assert expiring["expired"] == 2
    assert expiring["expiring"][1]["days_left"] == -1
    assert expiring["expiring"][2]["days_left"] == 14
    summary = training_reports.training_summary(seeded, as_of="2026-03-01")
    assert summary["courses"] == 3 and summary["enrolments"] == 5
    assert summary["by_status"] == {
        "booked": 0,
        "attended": 1,
        "passed": 3,
        "failed": 1,
        "cancelled": 0,
    }
    assert summary["pass_rate_pct"] == 75.0
    assert summary["mean_score_pct"] == 76.2
    assert summary["coverage_pct"] == 50.0 and summary["gaps"] == 2
    transcript = training_reports.operator_transcript(seeded, "OP1", as_of="2026-03-01")
    assert transcript["passed"] == 1
    assert transcript["hours_completed"] == 12.0
    assert transcript["gaps"] == 1
    forecast = training_reports.training_needs_forecast(seeded, within_days=365, as_of="2026-03-01")
    assert forecast["needs"] == [
        {"course_code": "PROC", "seats": 1, "duration_hours": 8.0, "total_hours": 8.0},
        {"course_code": "SAFE", "seats": 3, "duration_hours": 4.0, "total_hours": 12.0},
    ]
    assert forecast["total_seats"] == 4 and forecast["total_hours"] == 20.0


def test_list_filters(seeded: Store) -> None:
    assert [c["code"] for c in training.list_courses(seeded, kind="safety")] == ["SAFE"]
    assert [c["code"] for c in training.list_courses(seeded, required_for_role="all")] == ["SAFE"]
    passed = training.list_enrolments(seeded, operator_code="OP2", status="passed")
    assert [row["code"] for row in passed] == ["E3"]
    assert len(training.list_enrolments(seeded, course_code="SAFE")) == 3
