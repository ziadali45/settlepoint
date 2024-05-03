"""Dose-response trials: recording, verdicts, fitted curve, advice."""

from __future__ import annotations

import pytest

from settlepoint import chemicals, dose_opt
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def ferric(store: Store, plant: dict[str, object]) -> Store:
    chemicals.create_chemical(store, ACTOR, "FERRIC", "Ferric chloride", "kg", unit_cost_cents=80)
    return store


def test_record_trial_derives_removal_and_cost(ferric: Store) -> None:
    trial = dose_opt.record_trial(
        ferric,
        ACTOR,
        "T1",
        "NORTH",
        "FERRIC",
        "total_phosphorus",
        "2026-03-01",
        10.0,
        20000.0,
        6.0,
        1.5,
        temperature_c=14.0,
    )
    assert trial["removal_pct"] == pytest.approx(75.0)
    assert trial["removed_kg"] == pytest.approx(90.0)
    assert trial["chemical_kg"] == pytest.approx(200.0)
    assert trial["chemical_cost_cents"] == 16000
    assert trial["cost_per_kg_removed_cents"] == pytest.approx(177.78)
    assert trial["problems"] == []
    with pytest.raises(DomainError) as exc:
        dose_opt.record_trial(
            ferric,
            ACTOR,
            "T1",
            "NORTH",
            "FERRIC",
            "total_phosphorus",
            "2026-03-02",
            10.0,
            20000.0,
            6.0,
            1.5,
        )
    assert exc.value.code == "duplicate"
