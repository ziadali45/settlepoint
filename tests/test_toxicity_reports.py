"""Toxicity retests, compliance, due list and watchlist."""

from __future__ import annotations

import pytest

from settlepoint import (
    plants,
    toxicity,
    toxicity_programme_reports,
    toxicity_reports,
    toxicity_retests,
    toxicity_tests,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_toxicity import seed_programme, seed_test


def test_retest_workflow(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store, tu_limit=1.0)
    seed_test(store)
    retest = toxicity_retests.create_retest(
        store, ACTOR, "R1", "T1", "2026-03-05", "limit_exceedance", "sam"
    )
    assert retest["status"] == "open"
    assert retest["programme_code"] == "WET1"
    assert retest["plant_code"] == "NORTH"
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(store, ACTOR, "R1", "scheduled")
    assert exc.value.code == "invalid_input"
    scheduled = toxicity_retests.set_retest_status(
        store, ACTOR, "R1", "scheduled", retest_due_on="2026-03-20"
    )
    assert scheduled["due_on"] == "2026-03-20"
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(
            store,
            ACTOR,
            "R1",
            "complete",
            retest_replacement_test_code="T1",
            retest_completed_on="2026-03-21",
        )
    assert exc.value.code == "invalid_input"
    seed_test(store, "T2", sampled_on="2026-03-15")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(
            store,
            ACTOR,
            "R1",
            "complete",
            retest_replacement_test_code="T2",
            retest_completed_on="2026-03-14",
        )
    assert exc.value.code == "invalid_input"
    complete = toxicity_retests.set_retest_status(
        store,
        ACTOR,
        "R1",
        "complete",
        retest_replacement_test_code="T2",
        retest_completed_on="2026-03-16",
    )
    assert complete["status"] == "complete"
    assert complete["replacement_test_code"] == "T2"
    assert toxicity_retests.list_retests(store, "NORTH", "complete")[0]["code"] == "R1"
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(store, ACTOR, "R1", "cancelled")
    assert exc.value.code == "invalid_transition"
    scheduled_first = toxicity_retests.create_retest(
        store, ACTOR, "R2", "T2", "2026-03-17", "routine_repeat", "sam", retest_due_on="2026-04-01"
    )
    assert scheduled_first["status"] == "scheduled"
    cancelled = toxicity_retests.set_retest_status(store, ACTOR, "R2", "cancelled")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(DomainError) as exc:
        toxicity_retests.create_retest(
            store, ACTOR, "R3", "T2", "2026-03-01", "invalid_test", "sam"
        )
    assert exc.value.code == "invalid_input"
    toxicity_tests.void_test(store, ACTOR, "T2", "broken vial")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.create_retest(
            store, ACTOR, "R4", "T2", "2026-03-20", "invalid_test", "sam"
        )
    assert exc.value.code == "conflict"


def _seed_two_plants(store: Store) -> None:
    seed_programme(store)
    seed_test(store)
    seed_test(store, "T2", sampled_on="2026-04-01", control_survival_pct=80.0)
    toxicity_retests.create_retest(store, ACTOR, "R1", "T2", "2026-04-03", "invalid_test", "sam")
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 30000.0)
    seed_programme(store, "WET2", "SOUTH")
    mild = ((0.0, 100.0), (25.0, 98.0), (50.0, 95.0), (100.0, 90.0))
    seed_test(store, "T3", "WET2", series=mild)


def test_summary_trend_compare(store: Store, plant: dict[str, object]) -> None:
    _seed_two_plants(store)
    summary = toxicity_reports.toxicity_summary(store, "NORTH", "2026-03-01", "2026-04-30")
    assert summary["tests"] == 2
    assert summary["valid_tests"] == 1
    assert summary["invalid_tests"] == 1
    assert summary["exceedance_tests"] == 0
    assert summary["mean_toxic_units"] == 1.6
    assert summary["max_toxic_units"] == 1.6
    assert summary["open_retests"] == 1
    assert summary["partial"] is False
    trend = toxicity_reports.toxicity_trend(store, "NORTH")
    assert [m["month"] for m in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["max_toxic_units"] == 1.6
    assert trend["months"][1]["invalid_tests"] == 1
    assert trend["months"][1]["max_toxic_units"] is None
    compared = toxicity_reports.toxicity_compare(store, "2026-03-01", "2026-04-30")
    assert compared["best_plant"] == "NORTH"
    assert [p["plant_code"] for p in compared["plants"]] == ["NORTH", "SOUTH"]
    assert compared["plants"][1]["max_toxic_units"] is None
    assert compared["partial"] is False


def test_compliance_history_and_filtered_lists(store: Store, plant: dict[str, object]) -> None:
    _seed_two_plants(store)
    compliance = toxicity_programme_reports.programme_compliance(store, "WET1", "2026-04-30")
    assert compliance["compliant"] is True
    assert compliance["partial"] is False
    assert compliance["latest_valid_test"] == "T1"
    assert compliance["latest_toxic_units"] == 1.6
    assert compliance["latest_tu_fraction_of_limit"] == 0.8
    assert compliance["exceedance_rate_pct"] == 0.0
    assert compliance["invalid_tests"] == 1
    history = toxicity_programme_reports.programme_history(store, "WET1")
    assert [t["test_code"] for t in history["tests"]] == ["T1", "T2"]
    assert history["tests"][1]["valid"] is False
    assert toxicity_reports.exceedance_tests(store, "NORTH")["count"] == 0
    invalid = toxicity_reports.invalid_tests(store, "NORTH")
    assert invalid["count"] == 1
    assert invalid["tests"][0]["test_code"] == "T2"
    toxicity.set_programme_limit(store, ACTOR, "WET1", 1.0, 90.0)
    exceeded = toxicity_reports.exceedance_tests(store, "NORTH", "2026-03-01", "2026-04-30")
    assert exceeded["count"] == 1
    assert exceeded["tests"][0]["toxic_units"] == 1.6
    compliance = toxicity_programme_reports.programme_compliance(store, "WET1", "2026-04-30")
    assert compliance["compliant"] is False
    assert compliance["exceedance_rate_pct"] == 100.0


def test_due_and_watchlist(store: Store, plant: dict[str, object]) -> None:
    _seed_two_plants(store)
    due = toxicity_programme_reports.due_programmes(store, "NORTH", "2026-06-15", 30)
    assert due["overdue"] == 1
    assert due["due"][0]["code"] == "WET1"
    assert due["due"][0]["due_state"] == "overdue"
    assert due["due"][0]["next_due_on"] == "2026-05-30"
    assert due["due"][0]["days_left"] == -16
    watch = toxicity_programme_reports.toxicity_watchlist(store, "2026-06-15")
    assert watch["partial"] is False
    assert [p["programme_code"] for p in watch["programmes"]] == ["WET1", "WET2"]
    assert watch["programmes"][0]["reasons"] == [
        "toxic_units_near_or_above_limit",
        "latest_test_invalid",
        "programme_test_overdue",
        "open_retest",
    ]
    assert watch["programmes"][1]["reasons"] == ["programme_test_overdue"]
    assert watch["watch_fraction_of_limit"] == 0.8


def test_reports_partial_without_data(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    summary = toxicity_reports.toxicity_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["partial"] is True
    assert summary["max_toxic_units"] is None
    assert toxicity_reports.toxicity_trend(store, "NORTH")["partial"] is True
    compared = toxicity_reports.toxicity_compare(store, "2026-03-01", "2026-03-31")
    assert compared["partial"] is True
    assert compared["best_plant"] is None
    compliance = toxicity_programme_reports.programme_compliance(store, "WET1", "2026-03-31")
    assert compliance["partial"] is True
    assert compliance["compliant"] is False
    assert compliance["exceedance_rate_pct"] is None
    assert toxicity_programme_reports.programme_history(store, "WET1")["partial"] is True
    due = toxicity_programme_reports.due_programmes(store, "NORTH", "2026-03-31", 30)
    assert due["due"][0]["due_state"] == "never_validly_tested"
    assert due["due"][0]["days_left"] is None
    watch = toxicity_programme_reports.toxicity_watchlist(store, "2026-03-31")
    assert watch["partial"] is True
    assert watch["programmes"][0]["reasons"] == ["never_validly_tested"]


def test_retest_completion_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    seed_programme(store, "WET2")
    seed_test(store, "T0", sampled_on="2026-02-01")
    seed_test(store)
    seed_test(store, "T2", "WET2", sampled_on="2026-03-10")
    seed_test(store, "T3", sampled_on="2026-03-12")
    toxicity_tests.void_test(store, ACTOR, "T3", "broken vial")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.create_retest(
            store,
            ACTOR,
            "R0",
            "T1",
            "2026-03-05",
            "invalid_test",
            "sam",
            retest_due_on="2026-03-04",
        )
    assert exc.value.code == "invalid_input"
    toxicity_retests.create_retest(store, ACTOR, "R1", "T1", "2026-03-05", "invalid_test", "sam")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(
            store, ACTOR, "R1", "scheduled", retest_due_on="2026-03-04"
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(store, ACTOR, "R1", "complete")
    assert exc.value.code == "invalid_input"
    for replacement, code in (("T2", "invalid_input"), ("T3", "conflict"), ("T0", "invalid_input")):
        with pytest.raises(DomainError) as exc:
            toxicity_retests.set_retest_status(
                store,
                ACTOR,
                "R1",
                "complete",
                retest_replacement_test_code=replacement,
                retest_completed_on="2026-03-13",
            )
        assert exc.value.code == code
    seed_test(store, "T4", sampled_on="2026-03-03")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.set_retest_status(
            store,
            ACTOR,
            "R1",
            "complete",
            retest_replacement_test_code="T4",
            retest_completed_on="2026-03-04",
        )
    assert exc.value.code == "invalid_input"
