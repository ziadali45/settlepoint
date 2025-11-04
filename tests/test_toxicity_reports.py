"""Toxicity retests, compliance, due list and watchlist."""

from __future__ import annotations

import pytest

from settlepoint import toxicity, toxicity_retests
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
    toxicity.void_test(store, ACTOR, "T2", "broken vial")
    with pytest.raises(DomainError) as exc:
        toxicity_retests.create_retest(
            store, ACTOR, "R4", "T2", "2026-03-20", "invalid_test", "sam"
        )
    assert exc.value.code == "conflict"
