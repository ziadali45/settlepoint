"""WET programmes, tests, dilutions and evaluation verdicts."""

from __future__ import annotations

import pytest

from settlepoint import toxicity, toxicity_evaluation, toxicity_tests
from tests.conftest import ACTOR, DomainError, Row, Store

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
    test = toxicity_tests.create_test(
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
        toxicity_tests.add_dilution(store, ACTOR, code, effluent_pct, replicates, mean, sd)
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
        toxicity_tests.create_test(
            store, ACTOR, "T9", "WET1", "2026-03-01", "2026-03-01", "Lab", 95.0
        )
    assert exc.value.code == "conflict"
    toxicity.set_programme_status(store, ACTOR, "WET1", "retired")
    with pytest.raises(DomainError) as exc:
        toxicity.set_programme_limit(store, ACTOR, "WET1", 1.0, 90.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        toxicity.set_programme_status(store, ACTOR, "WET1", "active")
    assert exc.value.code == "invalid_transition"


def test_acute_evaluation_exact_values(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    seed_test(store)
    result = toxicity_evaluation.evaluate_test(store, "T1")
    assert result["valid"] is True
    assert result["partial"] is False
    assert result["compliant"] is True
    assert result["problems"] == []
    assert result["lc50_pct"] == 62.5
    assert result["lc50_reached"] is True
    assert result["toxic_units"] == 1.6
    assert result["toxic_units_basis"] == "TUa=100/LC50"
    assert result["tu_limit"] == 2.0
    assert result["tu_fraction_of_limit"] == 0.8
    assert result["noec_pct"] == 12.5
    assert result["loec_pct"] == 25.0
    assert [d["inhibition_pct"] for d in result["dilutions"]] == [5.0, 10.0, 20.0, 40.0, 80.0]
    assert [d["significant"] for d in result["dilutions"]] == [False, False, True, True, True]
    assert result["significance_inhibition_pct"] == 20.0
    assert result["control_min_survival_pct"] == 90.0
    programme = toxicity.get_programme(store, "WET1")
    assert programme["tests"] == 1
    assert programme["latest_test_code"] == "T1"
    assert toxicity_tests.list_tests(store, "WET1", "NORTH", "recorded")[0]["code"] == "T1"
    assert [d["effluent_pct"] for d in toxicity_tests.list_dilutions(store, "T1")] == [
        0.0,
        6.25,
        12.5,
        25.0,
        50.0,
        100.0,
    ]
    toxicity.set_programme_limit(store, ACTOR, "WET1", 1.0, 90.0)
    exceeded = toxicity_evaluation.evaluate_test(store, "T1")
    assert exceeded["compliant"] is False
    assert exceeded["problems"] == ["toxic_units_above_limit"]
    assert exceeded["tu_fraction_of_limit"] == 1.6


def test_lc50_not_reached_bounds(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store, tu_limit=1.0)
    mild = ((0.0, 100.0), (25.0, 98.0), (50.0, 95.0), (100.0, 90.0))
    seed_test(store, series=mild)
    result = toxicity_evaluation.evaluate_test(store, "T1")
    assert result["lc50_pct"] is None
    assert result["lc50_reached"] is False
    assert result["toxic_units"] is None
    assert result["toxic_units_upper_bound"] == 1.0
    assert result["compliant"] is True
    assert result["noec_pct"] == 100.0
    assert result["loec_pct"] is None
    toxicity.set_programme_limit(store, ACTOR, "WET1", 0.5, 90.0)
    indeterminate = toxicity_evaluation.evaluate_test(store, "T1")
    assert indeterminate["partial"] is True
    assert indeterminate["compliant"] is False
    assert indeterminate["problems"] == ["toxic_units_indeterminate"]


def test_chronic_noec_toxic_units(store: Store, plant: dict[str, object]) -> None:
    toxicity.create_programme(
        store,
        ACTOR,
        "CHR1",
        "NORTH",
        "Chronic ceriodaphnia",
        "ceriodaphnia_dubia",
        "chronic",
        "reproduction",
        90,
        2.0,
    )
    series = ((0.0, 20.0), (12.5, 19.0), (25.0, 18.0), (50.0, 14.0), (100.0, 8.0))
    seed_test(store, "CT1", "CHR1", series=series, sd=1.5, replicates=10)
    result = toxicity_evaluation.evaluate_test(store, "CT1")
    assert result["ec50_pct"] == 83.333
    assert result["noec_pct"] == 25.0
    assert result["loec_pct"] == 50.0
    assert result["toxic_units"] == 4.0
    assert result["toxic_units_basis"] == "TUc=100/NOEC"
    assert result["compliant"] is False
    assert result["problems"] == ["toxic_units_above_limit"]


def test_chronic_all_significant_lower_bound(store: Store, plant: dict[str, object]) -> None:
    toxicity.create_programme(
        store,
        ACTOR,
        "CHR1",
        "NORTH",
        "Chronic ceriodaphnia",
        "ceriodaphnia_dubia",
        "chronic",
        "reproduction",
        90,
        2.0,
    )
    series = ((0.0, 20.0), (6.25, 10.0), (12.5, 8.0), (25.0, 5.0))
    seed_test(store, "CT1", "CHR1", series=series, sd=1.0, replicates=10)
    result = toxicity_evaluation.evaluate_test(store, "CT1")
    assert result["noec_pct"] is None
    assert result["loec_pct"] == 6.25
    assert result["toxic_units"] is None
    assert result["toxic_units_lower_bound"] == 16.0
    assert result["problems"] == ["toxic_units_above_limit"]
    toxicity.set_programme_limit(store, ACTOR, "CHR1", 20.0, 90.0)
    indeterminate = toxicity_evaluation.evaluate_test(store, "CT1")
    assert indeterminate["partial"] is True
    assert indeterminate["problems"] == ["toxic_units_indeterminate"]


def test_invalid_quality_criteria(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    seed_test(
        store,
        control_survival_pct=80.0,
        test_temperature_c=30.0,
        test_dissolved_oxygen_mg_l=3.0,
        test_ph=5.0,
    )
    result = toxicity_evaluation.evaluate_test(store, "T1")
    assert result["valid"] is False
    assert result["compliant"] is False
    assert result["problems"] == [
        "control_survival_below_minimum",
        "dissolved_oxygen_below_minimum",
        "temperature_out_of_range",
        "ph_out_of_range",
    ]
    assert result["lc50_pct"] == 62.5
    seed_test(store, "T2", sampled_on="2026-04-01", sd=40.0)
    cv_result = toxicity_evaluation.evaluate_test(store, "T2")
    assert cv_result["valid"] is False
    assert cv_result["problems"] == ["control_cv_above_maximum"]
    zero_series = ((0.0, 0.0), (25.0, 0.0), (50.0, 0.0), (100.0, 0.0))
    seed_test(store, "T3", sampled_on="2026-05-01", series=zero_series, sd=0.0)
    zero_result = toxicity_evaluation.evaluate_test(store, "T3")
    assert zero_result["valid"] is False
    assert zero_result["problems"] == ["control_response_zero"]
    assert zero_result["dilutions"] == []
    assert zero_result["lc50_pct"] is None


def test_partial_and_voided_tests(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    toxicity_tests.create_test(store, ACTOR, "T1", "WET1", "2026-03-01", "2026-03-01", "Lab", 96.0)
    empty = toxicity_evaluation.evaluate_test(store, "T1")
    assert empty["partial"] is True
    assert empty["compliant"] is False
    assert empty["problems"] == ["control_dilution_missing", "too_few_dilutions"]
    toxicity_tests.add_dilution(store, ACTOR, "T1", 0.0, 4, 100.0, 5.0)
    toxicity_tests.add_dilution(store, ACTOR, "T1", 100.0, 4, 20.0, 5.0)
    thin = toxicity_evaluation.evaluate_test(store, "T1")
    assert thin["partial"] is True
    assert thin["problems"] == ["too_few_dilutions"]
    assert thin["lc50_pct"] == 62.5
    voided = toxicity_tests.void_test(store, ACTOR, "T1", "sample spilled")
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "sample spilled"
    result = toxicity_evaluation.evaluate_test(store, "T1")
    assert result["valid"] is False
    assert "test_voided" in result["problems"]
    with pytest.raises(DomainError) as exc:
        toxicity_tests.void_test(store, ACTOR, "T1", "again")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        toxicity_tests.add_dilution(store, ACTOR, "T1", 50.0, 4, 60.0, 5.0)
    assert exc.value.code == "conflict"
    assert toxicity_evaluation.evaluated_tests(store, "WET1") == []


def test_test_and_dilution_input_refused(store: Store, plant: dict[str, object]) -> None:
    seed_programme(store)
    with pytest.raises(DomainError) as exc:
        toxicity_tests.create_test(
            store, ACTOR, "T1", "WET1", "2026-03-02", "2026-03-01", "Lab", 96.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        toxicity_tests.create_test(
            store, ACTOR, "T1", "WET1", "2026-03-01", "2026-03-01", "Lab", 101.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        toxicity_tests.create_test(
            store, ACTOR, "T1", "NOPE", "2026-03-01", "2026-03-01", "Lab", 96.0
        )
    assert exc.value.code == "not_found"
    seed_test(store, series=())
    with pytest.raises(DomainError) as exc:
        toxicity_tests.add_dilution(store, ACTOR, "T1", 101.0, 4, 50.0, 5.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        toxicity_tests.add_dilution(store, ACTOR, "T1", 50.0, 4, 101.0, 5.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        toxicity_tests.add_dilution(store, ACTOR, "T1", 50.0, 0, 50.0, 5.0)
    assert exc.value.code == "invalid_input"
    row = toxicity_tests.add_dilution(store, ACTOR, "T1", 0.0, 4, 100.0, 5.0)
    assert row["is_control"] is True
    with pytest.raises(DomainError) as exc:
        toxicity_tests.add_dilution(store, ACTOR, "T1", 0.0, 4, 99.0, 5.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        toxicity_evaluation.evaluate_test(store, "NOPE")
    assert exc.value.code == "not_found"
