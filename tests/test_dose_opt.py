"""Dose-response trials: recording, verdicts, fitted curve, advice."""

from __future__ import annotations

import pytest

from settlepoint import chemicals, dose_opt, dose_reports, plants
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


def test_recommendation_inverts_curve_and_prices_dose(ferric: Store) -> None:
    seed_curve(ferric)
    advice = dose_reports.recommend_dose(
        ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 1.2, 20000.0, current_dose_mg_l=80.0
    )
    assert advice["recommended_dose_mg_l"] == pytest.approx(40.0, abs=1.0)
    assert advice["predicted_effluent_mg_l"] == pytest.approx(1.2, abs=0.01)
    assert advice["chemical_kg_per_day"] == pytest.approx(800.0, abs=20.0)
    assert advice["removed_kg_per_day"] == pytest.approx(96.0)
    assert advice["cost_per_kg_removed_cents"] == pytest.approx(666.67, abs=20.0)
    assert advice["flags"] == ["over_dosing"]
    assert advice["daily_saving_cents"] == pytest.approx(64000, abs=2000)
    assert advice["partial"] is False
    under = dose_reports.recommend_dose(
        ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 1.2, 20000.0, current_dose_mg_l=10.0
    )
    assert under["flags"] == ["under_dosing"]
    assert under["current_predicted_effluent_mg_l"] == pytest.approx(2.4, abs=0.05)


def test_recommendation_refuses_to_invent_precision(ferric: Store) -> None:
    thin = dose_reports.recommend_dose(
        ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 1.2, 20000.0
    )
    assert thin["recommended_dose_mg_l"] is None
    assert thin["flags"] == ["insufficient_trials"]
    assert thin["partial"] is True
    seed_curve(ferric)
    unreachable = dose_reports.recommend_dose(
        ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 0.3, 20000.0
    )
    assert unreachable["reachable"] is False
    assert unreachable["best_achievable_mg_l"] == pytest.approx(0.6, abs=0.05)
    assert unreachable["flags"] == ["target_beyond_fitted_maximum"]
    met = dose_reports.recommend_dose(
        ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 6.5, 20000.0, current_dose_mg_l=10.0
    )
    assert met["recommended_dose_mg_l"] == 0.0
    assert "over_dosing" in met["flags"]


def test_summary_trend_and_compare(ferric: Store) -> None:
    seed_curve(ferric)
    summary = dose_reports.dose_summary(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert summary["trials"] == 6
    assert summary["mean_dose_mg_l"] == pytest.approx(26.167)
    assert summary["removed_kg"] == pytest.approx(440.91, abs=0.05)
    assert summary["chemical_kg"] == pytest.approx(3140.0)
    assert summary["chemical_cost_cents"] == 251200
    assert summary["cost_per_kg_removed_cents"] == pytest.approx(569.72, abs=0.5)
    assert summary["best_trial_code"] == "C0"
    assert summary["partial"] is False
    trend = dose_reports.dose_trend(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["months"][0]["trials"] == 6
    plants.create_plant(ferric, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = dose_reports.compare_dose_plants(
        ferric, "FERRIC", "total_phosphorus", "2026-03-01", "2026-03-31"
    )
    assert compared["cheapest_cost_per_kg"] == "NORTH"
    assert compared["plants"][-1]["plant_code"] == "SOUTH"
    assert compared["partial"] is True
    empty = dose_reports.dose_summary(ferric, "SOUTH", "FERRIC", "total_phosphorus")
    assert empty["partial"] is True
    assert empty["cost_per_kg_removed_cents"] is None


def test_zero_dose_and_temperature_refusals(ferric: Store) -> None:
    trial = dose_opt.record_trial(
        ferric,
        ACTOR,
        "Z1",
        "NORTH",
        "FERRIC",
        "total_phosphorus",
        "2026-03-01",
        0.0,
        20000.0,
        6.0,
        5.0,
    )
    assert trial["problems"] == ["removal_without_dose"]
    assert trial["chemical_cost_cents"] == 0
    with pytest.raises(DomainError) as exc:
        dose_opt.record_trial(
            ferric,
            ACTOR,
            "Z2",
            "NORTH",
            "FERRIC",
            "total_phosphorus",
            "2026-03-02",
            5.0,
            20000.0,
            6.0,
            3.0,
            temperature_c=45.0,
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError):
        dose_reports.recommend_dose(
            ferric, "NORTH", "FERRIC", "total_phosphorus", 6.0, 1.2, 20000.0, temperature_c=45.0
        )
    with pytest.raises(DomainError) as exc:
        dose_opt.record_trial(
            ferric,
            None,
            "Z3",
            "NORTH",
            "FERRIC",
            "total_phosphorus",
            "2026-03-03",
            5.0,
            20000.0,
            6.0,
            3.0,
        )
    assert exc.value.code == "actor_required"


def test_unpriced_chemical_and_cold_forecast_are_partial(ferric: Store) -> None:
    chemicals.create_chemical(ferric, ACTOR, "LIME", "Lime", "tonne", unit_cost_cents=9000)
    for index, dose in enumerate((2.0, 5.0, 10.0, 20.0, 40.0, 80.0)):
        removal = 0.9 * dose / (5.0 + dose)
        dose_opt.record_trial(
            ferric,
            ACTOR,
            f"L{index}",
            "NORTH",
            "LIME",
            "total_phosphorus",
            f"2026-03-{index + 1:02d}",
            dose,
            20000.0,
            6.0,
            round(6.0 * (1.0 - removal), 6),
            temperature_c=15.0,
        )
    advice = dose_reports.recommend_dose(
        ferric,
        "NORTH",
        "LIME",
        "total_phosphorus",
        6.0,
        1.2,
        20000.0,
        current_dose_mg_l=40.0,
        temperature_c=4.0,
    )
    assert advice["chemical_cost_cents_per_day"] is None
    assert advice["cost_per_kg_removed_cents"] is None
    assert "chemical_cost_unknown" in advice["flags"]
    assert "dose_near_recommendation" in advice["flags"]
    assert "temperature_outside_trialled_range" in advice["flags"]
    assert advice["confidence"] == "medium"
    assert advice["partial"] is True


def test_medium_confidence_with_four_trials(ferric: Store) -> None:
    for index, dose in enumerate((5.0, 10.0, 20.0, 40.0)):
        removal = 0.9 * dose / (5.0 + dose)
        dose_opt.record_trial(
            ferric,
            ACTOR,
            f"M{index}",
            "NORTH",
            "FERRIC",
            "total_phosphorus",
            f"2026-03-{index + 1:02d}",
            dose,
            20000.0,
            6.0,
            round(6.0 * (1.0 - removal), 6),
        )
    fit = dose_opt.fit_response(ferric, "NORTH", "FERRIC", "total_phosphorus")
    assert fit["confidence"] == "medium"
    assert fit["partial"] is False
