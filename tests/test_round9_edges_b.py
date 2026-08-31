"""Round 9 edge cases: list filters, guards and incomplete evidence."""

from __future__ import annotations

import pytest

from settlepoint import (
    billing,
    cctv,
    cctv_defects,
    lab_analysts,
    lab_capacity,
    lab_capacity_cost,
    lab_capacity_plan,
    lab_method_studies,
    lab_methods,
    lab_uncertainty,
    network_assets,
    odour_dispersion,
    odour_mitigations,
    odour_receptors,
    odour_scenarios,
    plants,
    sampling,
    trade,
    trade_discharges,
    trade_risk,
    trade_risk_inspections,
)
from tests.conftest import ACTOR, DomainError, Store, seed_catchments


def _seed_odour(store: Store) -> None:
    odour_dispersion.create_source(
        store,
        ACTOR,
        "INLET",
        "NORTH",
        "Inlet works",
        "inlet_works",
        10000.0,
        200.0,
        source_h2s_mg_s=50.0,
    )
    odour_dispersion.create_source(
        store, ACTOR, "SLUDGE", "NORTH", "Sludge pad", "sludge_handling", 5000.0, 100.0
    )
    odour_receptors.create_receptor(
        store, ACTOR, "HOUSES", "NORTH", "Houses", "residential", 500.0, 90.0, 0.5
    )
    odour_receptors.create_receptor(
        store, ACTOR, "SCHOOL", "NORTH", "School", "school", 300.0, 90.0, 1.0
    )
    odour_scenarios.create_scenario(
        store, ACTOR, "WEST", "NORTH", "West wind", 2.0, 270.0, "d", 20.0
    )
    odour_scenarios.create_scenario(store, ACTOR, "EAST", "NORTH", "East wind", 3.0, 90.0, "f", 5.0)


def test_odour_lists_frequency_and_run_guards(store: Store, plant: dict[str, object]) -> None:
    _seed_odour(store)
    sources = odour_dispersion.list_sources(store, "NORTH", "active", "inlet_works")
    assert [row["code"] for row in sources] == ["INLET"]
    assert sources[0]["emission_rate_ou_s"] == 10000.0
    assert [row["code"] for row in odour_dispersion.list_sources(store)] == ["INLET", "SLUDGE"]
    receptors = odour_receptors.list_receptors(store, "NORTH", "active", "school")
    assert [row["code"] for row in receptors] == ["SCHOOL"]
    assert receptors[0]["distance_m"] == 300.0
    # Receptors order by distance, so the school precedes the houses.
    assert [row["code"] for row in odour_receptors.list_receptors(store, "NORTH")] == [
        "SCHOOL",
        "HOUSES",
    ]
    scenarios = odour_scenarios.list_scenarios(store, "NORTH", "active", "f")
    assert [row["code"] for row in scenarios] == ["EAST"]
    assert scenarios[0]["frequency_pct"] == 5.0
    assert [row["code"] for row in odour_scenarios.list_scenarios(store)] == ["EAST", "WEST"]
    with pytest.raises(DomainError) as exc:
        odour_scenarios.create_scenario(
            store, ACTOR, "TOOOFTEN", "NORTH", "Too often", 2.0, 270.0, "d", 100.1
        )
    assert exc.value.code == "invalid_input"
    assert "frequency_pct" in exc.value.message
    run = odour_scenarios.run_dispersion(
        store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01"
    )
    assert run["predicted_ou_m3"] == 0.6631
    with pytest.raises(DomainError) as exc:
        odour_scenarios.run_dispersion(store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-02")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        odour_scenarios.get_run(store, "NOPE")
    assert exc.value.code == "not_found"


def test_mitigation_lists_and_wrong_source_compare(store: Store, plant: dict[str, object]) -> None:
    _seed_odour(store)
    odour_scenarios.run_dispersion(store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01")
    odour_mitigations.create_mitigation(
        store, ACTOR, "COVER", "INLET", "cover", 75.0, mitigation_cost="12000.50"
    )
    odour_mitigations.create_mitigation(
        store, ACTOR, "SCRUB", "SLUDGE", "scrubber", 50.0, mitigation_cost="10.00"
    )
    inlet = odour_mitigations.list_mitigations(store, "INLET")
    assert [row["code"] for row in inlet] == ["COVER"]
    assert inlet[0]["cost"] == "12000.50"
    assert inlet[0]["cost_cents"] == 1200050
    planned = odour_mitigations.list_mitigations(store, status="planned")
    assert [row["code"] for row in planned] == ["COVER", "SCRUB"]
    assert [row["source_name"] for row in planned] == ["Inlet works", "Sludge pad"]
    assert odour_mitigations.list_mitigations(store, status="active") == []
    with pytest.raises(DomainError) as exc:
        odour_mitigations.compare_mitigation(store, "R1", "SCRUB")
    assert exc.value.code == "invalid_input"
    assert "another source" in exc.value.message


def test_trade_risk_single_day_partial_list_and_not_found(
    store: Store, plant: dict[str, object]
) -> None:
    billing.create_customer(store, ACTOR, "ACME", "Acme Chemicals")
    trade.create_consent(store, ACTOR, "CONS1", "ACME", "NORTH", "2026-01-01", "2027-01-01", 250.0)
    trade_discharges.record_discharge(store, ACTOR, "CONS1", "2026-02-01", 100.0)
    first = trade_risk.assess(store, ACTOR, "A1", "CONS1", "2026-03-01")
    # One discharge day cannot show variability: cv 0, flagged partial.
    assert first["discharge_days"] == 1
    assert first["load_variability_cv"] == 0.0
    assert first["mean_utilisation_pct"] == 40.0
    assert first["total_score"] == 0.0
    assert first["band"] == "low"
    assert first["next_inspection_on"] == "2027-03-01"
    assert first["partial"] is True
    second = trade_risk.assess(store, ACTOR, "A2", "CONS1", "2026-03-02", toxic_substance_count=2)
    assert second["substance_score"] == 10.0
    assert second["total_score"] == 10.0
    listed = trade_risk.list_assessments(store, "CONS1", "NORTH", "low", "2026-03-01", "2026-03-31")
    assert [row["code"] for row in listed] == ["A2", "A1"]
    assert listed[0]["partial"] is True
    assert trade_risk.list_assessments(store, band="high") == []
    since = trade_risk.list_assessments(store, since="2026-03-02")
    assert [row["code"] for row in since] == ["A2"]
    with pytest.raises(DomainError) as exc:
        trade_risk.assess(store, ACTOR, "A2", "CONS1", "2026-03-03")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        trade_risk.get_assessment(store, "NOPE")
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError) as exc:
        trade_risk_inspections.get_inspection(store, "NOPE")
    assert exc.value.code == "not_found"


def _seed_lab(store: Store) -> None:
    lab_capacity.create_resource(store, ACTOR, "MET10", "NORTH", "ICP", "instrument", "metals", 10)
    lab_capacity.create_resource(store, ACTOR, "NUT5", "NORTH", "Bench", "bench", "nutrients", 5)
    lab_analysts.create_analyst(store, ACTOR, "ANA1", "NORTH", "Ana", 10)
    lab_analysts.set_analyst_skill(store, ACTOR, "ANA1", "metals", 3, "2026-01-01")
    lab_analysts.create_analyst(store, ACTOR, "ANA2", "NORTH", "Ben", 20)
    lab_analysts.set_analyst_skill(store, ACTOR, "ANA2", "nutrients", 2, "2026-01-01")
    lab_analysts.create_analyst(store, ACTOR, "ANA3", "NORTH", "Cid", 7)
    lab_analysts.set_analyst_skill(store, ACTOR, "ANA3", "solids", 1, "2026-01-01")
    lab_analysts.create_analyst(store, ACTOR, "NOSKILL", "NORTH", "Dee", 9)


def test_lab_bottlenecks_forecast_projection_and_what_if(
    store: Store, plant: dict[str, object]
) -> None:
    _seed_lab(store)
    capacities = lab_capacity_plan.group_capacities(store, "NORTH", "2026-03-01")
    assert capacities["metals"]["effective_capacity"] == 10
    assert capacities["metals"]["bottleneck"] == "both"
    assert capacities["nutrients"]["effective_capacity"] == 5
    assert capacities["nutrients"]["bottleneck"] == "resource"
    assert capacities["solids"]["analyst_capacity"] == 7
    assert capacities["solids"]["effective_capacity"] == 0
    assert capacities["organics"]["bottleneck"] == "none"
    analysts = {row["code"]: row for row in lab_analysts.list_analysts(store, "NORTH")}
    assert list(analysts) == ["ANA1", "ANA2", "ANA3", "NOSKILL"]
    assert analysts["NOSKILL"]["skills"] == []
    assert analysts["ANA1"]["skills"] == [
        {
            "method_group": "metals",
            "proficiency": 3,
            "certified_on": "2026-01-01",
            "expires_on": None,
        }
    ]
    # Weekly ammonia due 20 Feb projects to 6 Mar inside the window: one sample.
    sampling.create_schedule(
        store, ACTOR, "WEEKLY", "NORTH", "effluent", "ammonia_n", 7, "2026-02-20"
    )
    forecast = lab_capacity_plan.forecast_demand(store, "NORTH", "2026-03-01", "2026-03-07")
    assert forecast["days"] == 7
    assert forecast["schedules"] == 1
    assert forecast["demand_samples"] == 1
    assert forecast["capacity_samples"] == 35
    assert forecast["excess_samples"] == 0
    assert forecast["bottleneck_group"] is None
    assert forecast["partial"] is False
    nutrients = next(g for g in forecast["groups"] if g["method_group"] == "nutrients")
    assert nutrients["peak_day_demand"] == 1
    assert nutrients["peak_utilisation_pct"] == 20.0
    assert nutrients["headroom_samples"] == 34
    cost = lab_capacity_cost.cost_compare(
        store, "NORTH", "2026-03-01", "2026-03-07", "2.00", "5.00"
    )
    assert cost["recommendation"] == "within_capacity"
    assert cost["excess_samples"] == 0
    assert cost["overtime_total_cents"] == 0
    assert cost["outsource_total_cents"] == 0
    assert cost["saving_cents"] == 0
    assert cost["overtime_hours"] == 0.0
    with pytest.raises(DomainError) as exc:
        lab_capacity_cost.what_if(store, "NORTH", "2026-03-01", "2026-03-07", "nutrients")
    assert exc.value.code == "invalid_input"
    # Organics has neither demand nor capacity, so it is absent from the
    # forecast groups; adding both sides equally makes it jointly bound.
    organics = lab_capacity_cost.what_if(
        store,
        "NORTH",
        "2026-03-01",
        "2026-03-07",
        "organics",
        add_resource_capacity=5,
        add_analyst_capacity=5,
    )
    assert organics["demand_samples"] == 0
    assert organics["effective_capacity_before"] == 0
    assert organics["effective_capacity_after"] == 5
    assert organics["bottleneck_before"] == "none"
    assert organics["bottleneck_after"] == "both"
    assert organics["utilisation_pct_before"] is None
    assert organics["utilisation_pct_after"] == 0.0
    assert organics["excess_avoided"] == 0
    metals = lab_capacity_cost.what_if(
        store, "NORTH", "2026-03-01", "2026-03-07", "metals", add_analyst_capacity=5
    )
    assert metals["bottleneck_before"] == "both"
    assert metals["bottleneck_after"] == "resource"
    assert metals["effective_capacity_after"] == 10


def test_lab_capacity_guards_and_zero_demand_day(store: Store, plant: dict[str, object]) -> None:
    _seed_lab(store)
    with pytest.raises(DomainError) as exc:
        lab_analysts.set_analyst_skill(
            store, ACTOR, "ANA1", "nutrients", 2, "2026-02-01", skill_expires_on="2026-01-31"
        )
    assert exc.value.code == "invalid_input"
    assert "expires_on" in exc.value.message
    shift = lab_analysts.record_shift(store, ACTOR, "SH1", "ANA1", "2026-03-02", "day", 8.0)
    assert shift["hours"] == 8.0
    assert shift["status"] == "rostered"
    with pytest.raises(DomainError) as exc:
        lab_analysts.record_shift(store, ACTOR, "SH1", "ANA1", "2026-03-03", "swing", 8.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        lab_capacity.record_capacity_day(
            store, ACTOR, "D1", "NORTH", "metals", "2026-03-02", 10, 11, 0
        )
    assert exc.value.code == "invalid_input"
    assert "completed_samples" in exc.value.message
    with pytest.raises(DomainError) as exc:
        lab_capacity.record_capacity_day(
            store, ACTOR, "D2", "NORTH", "metals", "2026-03-02", 10, 5, 5, day_outsource_cost="1.00"
        )
    assert exc.value.code == "invalid_input"
    assert "outsource_cost" in exc.value.message
    zero = lab_capacity.record_capacity_day(
        store, ACTOR, "D0", "NORTH", "metals", "2026-03-02", 0, 0, 0
    )
    assert zero["completion_pct"] is None
    assert zero["overtime_cost"] == "0.00"
    assert zero["outsource_cost"] == "0.00"


def test_cost_compare_outsource_and_either(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    lab_capacity.create_resource(
        store, ACTOR, "SNUT1", "SOUTH", "South bench", "bench", "nutrients", 1
    )
    lab_analysts.create_analyst(store, ACTOR, "SANA1", "SOUTH", "Sue", 1)
    lab_analysts.set_analyst_skill(store, ACTOR, "SANA1", "nutrients", 2, "2026-01-01")
    for code in ("SS1", "SS2", "SS3"):
        sampling.create_schedule(
            store, ACTOR, code, "SOUTH", "effluent", "ammonia_n", 1, "2026-03-01"
        )
    forecast = lab_capacity_plan.forecast_demand(store, "SOUTH", "2026-03-01", "2026-03-07")
    assert forecast["demand_samples"] == 21
    assert forecast["capacity_samples"] == 7
    assert forecast["excess_samples"] == 14
    assert forecast["bottleneck_group"] == "nutrients"
    outsource = lab_capacity_cost.cost_compare(
        store, "SOUTH", "2026-03-01", "2026-03-07", "5.00", "2.00"
    )
    assert outsource["recommendation"] == "outsource"
    assert outsource["overtime_total_cents"] == 7000
    assert outsource["outsource_total_cents"] == 2800
    assert outsource["saving_cents"] == 4200
    assert outsource["overtime_hours"] == 2.8
    equal = lab_capacity_cost.cost_compare(
        store, "SOUTH", "2026-03-01", "2026-03-07", "3.00", "3.00"
    )
    assert equal["recommendation"] == "either"
    assert equal["overtime_total_cents"] == 4200
    assert equal["outsource_total_cents"] == 4200
    assert equal["saving_cents"] == 0
    assert equal["saving"] == "0.00"


def _method(store: Store, code: str = "M1", parameter: str = "ammonia_n") -> None:
    lab_methods.create_method(
        store,
        ACTOR,
        code,
        "NORTH",
        f"{parameter} method",
        parameter,
        "colorimetry",
        0.05,
        10.0,
        0.5,
        method_last_reviewed_on="2025-01-01",
        method_review_interval_days=365,
    )


def test_incomplete_and_failing_validation_studies(store: Store, plant: dict[str, object]) -> None:
    _method(store)
    linearity = lab_method_studies.record_study(
        store, ACTOR, "ST1", "M1", "2026-02-01", "linearity"
    )
    assert linearity["verdict"] == "incomplete"
    assert linearity["problems"] == ["missing_linearity_metrics"]
    limits = lab_method_studies.record_study(
        store, ACTOR, "ST2", "M1", "2026-02-02", "lod_loq", study_lod=0.01
    )
    assert limits["verdict"] == "incomplete"
    assert limits["problems"] == ["missing_detection_limits"]
    zero_lod = lab_method_studies.record_study(
        store, ACTOR, "ST3", "M1", "2026-02-03", "lod_loq", study_lod=0.0, study_loq=0.01
    )
    assert zero_lod["verdict"] == "fail"
    assert zero_lod["problems"] == ["lod_not_positive"]
    recovery = lab_method_studies.record_study(
        store, ACTOR, "ST4", "M1", "2026-02-04", "recovery", study_recovery_pct=130.0
    )
    assert recovery["verdict"] == "fail"
    assert recovery["problems"] == ["recovery_outside_band"]
    precision = lab_method_studies.record_study(
        store, ACTOR, "ST5", "M1", "2026-02-05", "precision"
    )
    assert precision["verdict"] == "incomplete"
    assert precision["problems"] == ["missing_rsd"]
    with pytest.raises(DomainError) as exc:
        lab_method_studies.record_study(
            store,
            ACTOR,
            "ST6",
            "M1",
            "2026-02-06",
            "linearity",
            study_slope=1.0,
            study_r_squared=1.01,
        )
    assert exc.value.code == "invalid_input"
    assert "r_squared" in exc.value.message
    with pytest.raises(DomainError) as exc:
        lab_method_studies.record_study(
            store, ACTOR, "ST7", "M1", "2026-02-07", "lod_loq", study_lod=0.02, study_loq=0.01
        )
    assert exc.value.code == "invalid_input"
    assert "loq" in exc.value.message
    with pytest.raises(DomainError) as exc:
        lab_method_studies.record_study(
            store, ACTOR, "ST1", "M1", "2026-02-08", "precision", study_rsd_pct=5.0
        )
    assert exc.value.code == "duplicate"
    method = lab_methods.get_method(store, "M1")
    assert method["studies"] == 5
    assert method["passing_studies"] == 0


def test_retired_method_guards_and_duplicate_budget_qc(
    store: Store, plant: dict[str, object]
) -> None:
    _method(store)
    _method(store, "M2", "bod5")
    assert lab_uncertainty.evaluate_qc([]) == ("accept", [])
    budget = lab_uncertainty.create_budget(store, ACTOR, "U1", "M2", "2026-02-01", 10.0)
    assert budget["combined_uncertainty"] == 0.0
    assert budget["partial"] is True
    with pytest.raises(DomainError) as exc:
        lab_uncertainty.create_budget(store, ACTOR, "U1", "M2", "2026-02-02", 10.0)
    assert exc.value.code == "duplicate"
    qc = lab_uncertainty.record_qc(store, ACTOR, "Q1", "M2", "2026-02-01", 10.0)
    assert qc["z_score"] == 0.0
    assert qc["verdict"] == "accept"
    assert qc["rules"] == []
    with pytest.raises(DomainError) as exc:
        lab_uncertainty.record_qc(store, ACTOR, "Q1", "M2", "2026-02-02", 10.0)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        lab_method_studies.review_method(store, ACTOR, "M1", "2024-12-31")
    assert exc.value.code == "invalid_input"
    assert "reviewed_on" in exc.value.message
    assert lab_methods.set_method_status(store, ACTOR, "M1", "retired")["status"] == "retired"
    assert lab_methods.set_method_status(store, ACTOR, "M2", "retired")["status"] == "retired"
    with pytest.raises(DomainError) as exc:
        lab_method_studies.record_study(
            store, ACTOR, "ST9", "M1", "2026-02-09", "precision", study_rsd_pct=5.0
        )
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        lab_method_studies.review_method(store, ACTOR, "M1", "2026-02-10")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        lab_uncertainty.create_budget(store, ACTOR, "U2", "M2", "2026-02-03", 10.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        lab_uncertainty.record_qc(store, ACTOR, "Q2", "M2", "2026-02-03", 10.0)
    assert exc.value.code == "conflict"


def test_cctv_service_grade_and_abandoned_guards(store: Store, plant: dict[str, object]) -> None:
    assert cctv.recommendation(2, 3) == {
        "action": "cleaning_jetting",
        "urgency": "planned",
        "rationale": "service grade 3: clean and re-survey",
    }
    seed_catchments(store)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.0, 55.0, 52.0)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.0, 54.0, 51.0)
    network_assets.create_manhole(store, ACTOR, "MH3", "NE", 3.0, 53.0, 50.0)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 100.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 300, 100.0, "concrete")
    survey = cctv.create_survey(store, ACTOR, "S1", "P1", "2026-01-10", 100.0)
    assert survey["coverage_pct"] == 100.0
    assert survey["overall_grade"] == 1
    with pytest.raises(DomainError) as exc:
        cctv.get_survey(store, "NOPE")
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError) as exc:
        cctv_defects.add_defect(store, ACTOR, "D1", "S1", "ROO", 10.0, extent_pct=101.0)
    assert exc.value.code == "invalid_input"
    assert "extent_pct" in exc.value.message
    abandoned = cctv.create_survey(
        store, ACTOR, "SAB", "P1", "2026-01-11", 40.0, status="abandoned"
    )
    assert abandoned["coverage_pct"] == 40.0
    assert abandoned["status"] == "abandoned"
    with pytest.raises(DomainError) as exc:
        cctv_defects.add_defect(store, ACTOR, "D2", "SAB", "ROO", 10.0)
    assert exc.value.code == "conflict"
    assert network_assets.set_pipe_status(store, ACTOR, "P2", "abandoned")["status"] == "abandoned"
    with pytest.raises(DomainError) as exc:
        cctv.create_survey(store, ACTOR, "S2", "P2", "2026-01-12", 100.0)
    assert exc.value.code == "conflict"
    assert "abandoned" in exc.value.message
    segment = cctv_defects.segment_grade(store, "P1")
    assert segment["latest_survey_code"] == "S1"
    assert segment["surveys"] == 2
    assert segment["partial"] is False
