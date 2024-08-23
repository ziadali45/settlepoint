"""Biosolids QA verdicts, retests, release decisions and reporting."""

from __future__ import annotations

import pytest

from settlepoint import biosolids_qa, biosolids_reports, sludge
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
