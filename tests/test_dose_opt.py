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


def seed_curve(store: Store, plant_code: str = "NORTH", prefix: str = "C") -> None:
    """Trials lying exactly on Rmax=90%, K=5 mg/L at influent 6 mg/L."""
    for index, dose in enumerate((2.0, 5.0, 10.0, 20.0, 40.0, 80.0)):
        removal = 0.9 * dose / (5.0 + dose)
        dose_opt.record_trial(
            store,
            ACTOR,
            f"{prefix}{index}",
            plant_code,
            "FERRIC",
            "total_phosphorus",
            f"2026-03-{index + 1:02d}",
            dose,
            20000.0,
            6.0,
            round(6.0 * (1.0 - removal), 6),
            temperature_c=15.0,
        )


def test_fit_recovers_known_curve(ferric: Store) -> None:
    seed_curve(ferric)
    fit = dose_opt.fit_response(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert fit["trials_used"] == 6
    assert fit["trials_excluded"] == 0
    assert fit["max_removal_pct"] == pytest.approx(90.0, abs=0.5)
    assert fit["half_saturation_mg_l"] == pytest.approx(5.0, abs=0.25)
    assert fit["r_squared"] == pytest.approx(1.0, abs=0.001)
    assert fit["confidence"] == "high"
    assert fit["partial"] is False
    at_ten = next(point for point in fit["curve"] if point["dose_mg_l"] == 10.0)
    assert at_ten["predicted_removal_pct"] == pytest.approx(60.0, abs=0.5)


def test_fit_is_partial_when_data_thin(ferric: Store) -> None:
    dose_opt.record_trial(
        ferric,
        ACTOR,
        "A1",
        "NORTH",
        "FERRIC",
        "total_phosphorus",
        "2026-03-01",
        5.0,
        20000.0,
        6.0,
        3.0,
    )
    dose_opt.record_trial(
        ferric,
        ACTOR,
        "A2",
        "NORTH",
        "FERRIC",
        "total_phosphorus",
        "2026-03-02",
        10.0,
        20000.0,
        6.0,
        7.0,
    )
    fit = dose_opt.fit_response(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert fit["trials_used"] == 1
    assert fit["trials_excluded"] == 1
    assert fit["confidence"] == "low"
    assert fit["partial"] is True
    assert "max_removal_pct" not in fit
    listed = dose_opt.list_trials(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert [row["code"] for row in listed] == ["A1", "A2"]
    assert listed[1]["problems"] == ["negative_removal", "dose_without_removal"]
    assert dose_opt.list_trials(ferric, parameter="bod5") == []
