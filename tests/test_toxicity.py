"""WET programmes, tests, dilutions and evaluation verdicts."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import toxicity
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]
ACUTE_SERIES = ((0.0, 100.0), (6.25, 95.0), (12.5, 90.0), (25.0, 80.0), (50.0, 60.0), (100.0, 20.0))


def seed_programme(
    store: Store,
    code: str = "WET1",
    plant_code: str = "NORTH",
    tu_limit: float = 2.0,
    interval_days: int = 90,
) -> Row:
    return toxicity.create_programme(
        store,
        ACTOR,
        code,
        plant_code,
        "Acute daphnia",
        "daphnia_magna",
        "acute",
        "survival",
        interval_days,
        tu_limit,
    )


def seed_test(
    store: Store,
    code: str = "T1",
    programme_code: str = "WET1",
    sampled_on: str = "2026-03-01",
    series: tuple[tuple[float, float], ...] = ACUTE_SERIES,
    control_survival_pct: float = 96.0,
    sd: float = 5.0,
    replicates: int = 4,
    **bench: float,
) -> Row:
    test = toxicity.create_test(
        store,
        ACTOR,
        code,
        programme_code,
        sampled_on,
        sampled_on,
        "North Lab",
        control_survival_pct,
        **bench,  # type: ignore[arg-type]
    )
    for effluent_pct, mean in series:
        toxicity.add_dilution(store, ACTOR, code, effluent_pct, replicates, mean, sd)
    return test


def test_species_catalogue_and_programme_register(store: Store, plant: dict[str, object]) -> None:
    catalogue = toxicity.species_catalogue()
    assert catalogue["partial"] is False
    assert [s["species"] for s in catalogue["species"]] == [
        "ceriodaphnia_dubia",
        "chironomus_riparius",
        "daphnia_magna",
        "mysidopsis_bahia",
        "pimephales_promelas",
        "selenastrum_capricornutum",
    ]
    programme = seed_programme(store)
    assert programme["status"] == "active"
    assert programme["tu_limit"] == 2.0
    assert programme["control_min_survival_pct"] == 90.0
    assert programme["tests"] == 0
    assert programme["latest_test_code"] is None
    assert toxicity.list_programmes(store, "NORTH", "active")[0]["code"] == "WET1"
    assert toxicity.list_programmes(store, None, "retired") == []
    with pytest.raises(DomainError) as exc:
        toxicity.create_programme(
            store, ACTOR, "WET2", "NORTH", "Bad", "daphnia_magna", "chronic", "survival", 90, 2.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        seed_programme(store)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        toxicity.create_programme(
            store, None, "WET3", "NORTH", "X", "daphnia_magna", "acute", "survival", 90, 2.0
        )
    assert exc.value.code == "actor_required"
    limited = toxicity.set_programme_limit(store, ACTOR, "WET1", 1.5, 85.0)
    assert limited["tu_limit"] == 1.5
    assert limited["control_min_survival_pct"] == 85.0
    assert toxicity.set_programme_status(store, ACTOR, "WET1", "suspended")["status"] == (
        "suspended"
    )
    with pytest.raises(DomainError) as exc:
        toxicity.create_test(store, ACTOR, "T9", "WET1", "2026-03-01", "2026-03-01", "Lab", 95.0)
    assert exc.value.code == "conflict"
    toxicity.set_programme_status(store, ACTOR, "WET1", "retired")
    with pytest.raises(DomainError) as exc:
        toxicity.set_programme_limit(store, ACTOR, "WET1", 1.0, 90.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        toxicity.set_programme_status(store, ACTOR, "WET1", "active")
    assert exc.value.code == "invalid_transition"
