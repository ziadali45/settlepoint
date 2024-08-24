"""Biosolids QA verdicts, retests, release decisions and reporting."""

from __future__ import annotations

import pytest

from settlepoint import biosolids_qa, biosolids_reports, biosolids_summary, plants, sludge
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

GOOD: dict[str, float] = {
    "dry_solids_pct": 25.0,
    "volatile_solids_pct": 60.0,
    "e_coli_cfu_per_g_ds": 500.0,
    "cadmium_mg_kg_ds": 10.0,
    "lead_mg_kg_ds": 100.0,
    "zinc_mg_kg_ds": 1000.0,
    "copper_mg_kg_ds": 500.0,
    "nickel_mg_kg_ds": 100.0,
    "mercury_mg_kg_ds": 5.0,
    "nitrogen_pct_ds": 4.0,
    "phosphorus_pct_ds": 2.0,
}


@pytest.fixture()
def batches(store: Store, plant: dict[str, object]) -> Store:
    sludge.create_sludge_batch(store, ACTOR, "SB1", "NORTH", "2026-03-01", 100.0, 25.0)
    sludge.create_sludge_batch(store, ACTOR, "SB2", "NORTH", "2026-03-05", 80.0, 22.0)
    return store


def sample(
    store: Store,
    code: str,
    batch: str = "SB1",
    on_date: str = "2026-03-10",
    route: str = "land_application",
    **overrides: object,
) -> dict[str, object]:
    values: dict[str, object] = {**GOOD, "vs_reduction_pct": 45.0}
    values.update(overrides)
    return biosolids_qa.record_sample(
        store,
        ACTOR,
        code,
        batch,
        on_date,
        route,
        **values,  # type: ignore[arg-type]
    )


def test_pass_verdict_names_worst_parameter(batches: Store) -> None:
    row = sample(batches, "Q1")
    assert row["verdict"] == "pass"
    assert row["worst_parameter"] == "vs_reduction_pct"
    assert row["worst_ratio_to_limit"] == 0.8444
    assert row["failed_parameters"] == []
    assert row["conditional_parameters"] == []
    assert row["nitrogen_kg_per_dry_tonne"] == 40.0
    assert row["phosphorus_kg_per_dry_tonne"] == 20.0
    by_parameter = {entry["parameter"]: entry for entry in row["assessments"]}
    assert by_parameter["cadmium_mg_kg_ds"]["ratio_to_limit"] == 0.2564
    assert by_parameter["dry_solids_pct"]["state"] == "pass"
    assert by_parameter["salmonella_detected"]["ratio_to_limit"] is None
    assert biosolids_qa.get_sample(batches, "Q1")["verdict"] == "pass"
    limits = biosolids_qa.route_limits("land_application")
    assert limits["conditional_ratio"] == 0.9
    assert {"parameter": "cadmium_mg_kg_ds", "kind": "max", "limit": 39.0} in limits["limits"]


def test_conditional_and_fail_verdicts(batches: Store) -> None:
    conditional = sample(batches, "Q1", cadmium_mg_kg_ds=36.0)
    assert conditional["verdict"] == "conditional"
    assert conditional["worst_parameter"] == "cadmium_mg_kg_ds"
    assert conditional["worst_ratio_to_limit"] == 0.9231
    assert conditional["conditional_parameters"] == ["cadmium_mg_kg_ds"]
    failed = sample(batches, "Q2", batch="SB2", cadmium_mg_kg_ds=50.0, zinc_mg_kg_ds=3000.0)
    assert failed["verdict"] == "fail"
    assert failed["failed_parameters"] == ["cadmium_mg_kg_ds", "zinc_mg_kg_ds"]
    assert failed["worst_parameter"] == "cadmium_mg_kg_ds"
    assert failed["worst_ratio_to_limit"] == 1.2821
    pathogen = sample(batches, "Q3", on_date="2026-03-11", salmonella_detected=True)
    assert pathogen["verdict"] == "fail"
    assert pathogen["worst_parameter"] == "salmonella_detected"
    assert pathogen["worst_ratio_to_limit"] is None
    missing = sample(batches, "Q4", batch="SB2", on_date="2026-03-12", vs_reduction_pct=None)
    assert missing["verdict"] == "conditional"
    assert missing["conditional_parameters"] == ["vs_reduction_pct"]


def test_route_tiers_judge_the_same_sample(batches: Store) -> None:
    row = sample(batches, "Q1")
    stored = biosolids_qa.get_sample_row(batches, "Q1")
    assert row["verdict"] == "pass"
    assert biosolids_qa.sample_verdict(stored, "composting")["verdict"] == "fail"
    assert biosolids_qa.sample_verdict(stored, "composting")["worst_parameter"] == "dry_solids_pct"
    assert biosolids_qa.sample_verdict(stored, "landfill")["verdict"] == "pass"
    assert biosolids_qa.sample_verdict(stored, "incineration")["verdict"] == "conditional"
    assert biosolids_qa.sample_verdict(stored, "external_digestion")["verdict"] == "pass"
    assert biosolids_qa.sample_verdict(stored, "other")["verdict"] == "pass"
    with pytest.raises(DomainError) as exc:
        biosolids_qa.route_limits("ocean_dumping")
    assert exc.value.code == "invalid_input"


def test_retest_workflow(batches: Store) -> None:
    failed = sample(batches, "Q1", cadmium_mg_kg_ds=50.0)
    assert failed["verdict"] == "fail"
    retest = sample(batches, "Q2", on_date="2026-03-15", sample_kind="retest", supersedes_code="Q1")
    assert retest["verdict"] == "pass"
    assert retest["supersedes_code"] == "Q1"
    latest = biosolids_reports.latest_sample(batches, "SB1")
    assert latest is not None and latest["code"] == "Q2"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q3", on_date="2026-03-16", sample_kind="retest", supersedes_code="Q2")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q3", sample_kind="retest")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q3", supersedes_code="Q1")
    assert exc.value.code == "invalid_input"
    other = sample(batches, "Q4", batch="SB2", cadmium_mg_kg_ds=50.0)
    assert other["verdict"] == "fail"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q5", on_date="2026-03-16", sample_kind="retest", supersedes_code="Q4")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        sample(
            batches,
            "Q5",
            batch="SB2",
            on_date="2026-03-09",
            sample_kind="retest",
            supersedes_code="Q4",
        )
    assert exc.value.code == "invalid_input"


def test_batch_qa_standing(batches: Store) -> None:
    empty = biosolids_reports.batch_qa(batches, "SB1")
    assert empty["release_state"] == "no_sample"
    assert empty["eligible_routes"] == []
    assert empty["partial"] is True
    sample(batches, "Q1")
    standing = biosolids_reports.batch_qa(batches, "SB1")
    assert standing["release_state"] == "awaiting_decision"
    assert standing["dry_tonnes"] == 25.0
    assert standing["nitrogen_kg_in_batch"] == 1000.0
    assert standing["phosphorus_kg_in_batch"] == 500.0
    routes = {entry["route"]: entry["verdict"] for entry in standing["eligible_routes"]}
    assert routes == {
        "land_application": "pass",
        "composting": "fail",
        "incineration": "conditional",
        "landfill": "pass",
        "external_digestion": "pass",
        "other": "pass",
    }
    assert standing["partial"] is False


def test_release_hold_reject_transitions(batches: Store) -> None:
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D1", "SB1", "held", "2026-03-10")
    assert exc.value.code == "conflict"
    sample(batches, "Q1", cadmium_mg_kg_ds=50.0)
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D1", "SB1", "released", "2026-03-11")
    assert exc.value.code == "conflict"
    held = biosolids_reports.decide_batch(
        batches, ACTOR, "D1", "SB1", "held", "2026-03-11", reason="cadmium failure"
    )
    assert held["decision"] == "held"
    assert held["sample_verdict"] == "fail"
    assert held["worst_parameter"] == "cadmium_mg_kg_ds"
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D2", "SB1", "held", "2026-03-12")
    assert exc.value.code == "invalid_transition"
    sample(batches, "Q2", on_date="2026-03-15", sample_kind="retest", supersedes_code="Q1")
    released = biosolids_reports.decide_batch(batches, ACTOR, "D2", "SB1", "released", "2026-03-16")
    assert released["sample_code"] == "Q2"
    assert biosolids_reports.batch_qa(batches, "SB1")["release_state"] == "released"
    recalled = biosolids_reports.decide_batch(
        batches, ACTOR, "D3", "SB1", "held", "2026-03-17", reason="audit query"
    )
    assert recalled["decision"] == "held"
    decisions = biosolids_reports.list_decisions(batches, "SB1")
    assert [row["code"] for row in decisions] == ["D1", "D2", "D3"]
    assert [row["code"] for row in biosolids_reports.list_decisions(batches, None, "held")] == [
        "D1",
        "D3",
    ]


def test_conditional_release_and_rejection_rules(batches: Store) -> None:
    sample(batches, "Q1", cadmium_mg_kg_ds=36.0)
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D1", "SB1", "released", "2026-03-11")
    assert exc.value.code == "invalid_input"
    released = biosolids_reports.decide_batch(
        batches, ACTOR, "D1", "SB1", "released", "2026-03-11", reason="within ceiling limit"
    )
    assert released["sample_verdict"] == "conditional"
    sample(batches, "Q2", batch="SB2", cadmium_mg_kg_ds=50.0)
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D2", "SB2", "rejected", "2026-03-11")
    assert exc.value.code == "invalid_input"
    rejected = biosolids_reports.decide_batch(
        batches, ACTOR, "D2", "SB2", "rejected", "2026-03-11", reason="cadmium failure"
    )
    assert rejected["decision"] == "rejected"
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D3", "SB2", "held", "2026-03-12")
    assert exc.value.code == "invalid_transition"
    with pytest.raises(DomainError) as exc:
        biosolids_reports.decide_batch(batches, ACTOR, "D1", "SB1", "held", "2026-03-09")
    assert exc.value.code == "invalid_input"


def test_sample_refusals(batches: Store) -> None:
    sample(batches, "Q1")
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q1", on_date="2026-03-11")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q2", on_date="2026-02-28")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q2", dry_solids_pct=101.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q2", cadmium_mg_kg_ds=-1.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q2", salmonella_detected=1)
    assert exc.value.code == "invalid_input"
    sludge.transition_sludge_batch(
        batches, ACTOR, "SB2", "disposed", disposal_route="landfill", disposed_on="2026-03-20"
    )
    with pytest.raises(DomainError) as exc:
        sample(batches, "Q2", batch="SB2", on_date="2026-03-21")
    assert exc.value.code == "conflict"
    listed = biosolids_reports.list_samples(batches, "NORTH", None, "land_application", "pass")
    assert [row["code"] for row in listed] == ["Q1"]


def test_qa_summary_trend_cohorts_and_compare(batches: Store) -> None:
    sample(batches, "Q1")
    biosolids_reports.decide_batch(batches, ACTOR, "D1", "SB1", "released", "2026-03-11")
    sample(batches, "Q2", batch="SB2", cadmium_mg_kg_ds=50.0)
    sample(
        batches, "Q3", batch="SB2", on_date="2026-04-02", sample_kind="retest", supersedes_code="Q2"
    )
    sample(batches, "Q4", on_date="2026-04-03", route="landfill", dry_solids_pct=30.0)
    summary = biosolids_summary.qa_summary(batches, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["samples"] == 2
    assert summary["batches_sampled"] == 2
    assert summary["verdict_counts"] == {"pass": 1, "conditional": 0, "fail": 1}
    assert summary["pass_rate_pct"] == 50.0
    assert summary["retests"] == 0
    assert summary["mean_dry_solids_pct"] == 25.0
    assert summary["metal_maxima_mg_kg_ds"]["cadmium_mg_kg_ds"] == 50.0
    assert summary["worst_parameter_frequency"] == [{"parameter": "cadmium_mg_kg_ds", "samples": 1}]
    assert summary["decision_counts"] == {"released": 1, "held": 0, "rejected": 0}
    assert summary["partial"] is False
    trend = biosolids_summary.qa_trend(batches, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][1]["retests"] == 1
    assert trend["months"][1]["pass_rate_pct"] == 100.0
    cohorts = biosolids_summary.route_cohorts(batches, "NORTH")
    by_route = {cohort["route"]: cohort for cohort in cohorts["cohorts"]}
    assert by_route["land_application"]["samples"] == 3
    assert by_route["land_application"]["pass_rate_pct"] == 66.7
    assert by_route["landfill"]["pass_rate_pct"] == 100.0
    assert cohorts["weakest_route"] == "land_application"
    assert cohorts["partial"] is False
    plants.create_plant(batches, ACTOR, "SOUTH", "South Works", 20000.0)
    sludge.create_sludge_batch(batches, ACTOR, "SB9", "SOUTH", "2026-03-01", 50.0, 25.0)
    sample(batches, "Q9", batch="SB9")
    compared = biosolids_summary.compare_qa_plants(batches, "2026-03-01", "2026-03-31")
    assert compared["best_pass_rate_plant"] == "SOUTH"
    assert [row["plant_code"] for row in compared["plants"]] == ["SOUTH", "NORTH"]
    empty = biosolids_summary.qa_summary(batches, "SOUTH", "2026-05-01", "2026-05-31")
    assert empty["samples"] == 0
    assert empty["pass_rate_pct"] is None
    assert empty["partial"] is True
    no_cohorts = biosolids_summary.route_cohorts(batches, "SOUTH", "2026-05-01", "2026-05-31")
    assert no_cohorts["cohorts"] == []
    assert no_cohorts["weakest_route"] is None
    assert no_cohorts["partial"] is True
