"""Rehabilitation prioritisation: candidates, programmes, schemes, benefit."""

from __future__ import annotations

import pytest

from settlepoint import (
    cctv,
    cctv_defects,
    network,
    network_assets,
    network_events,
    rehab_benefit_reports,
    rehab_benefits,
    rehab_candidate_assessment,
    rehab_candidates,
    rehab_programmes,
    rehab_scheme_options,
    rehab_schemes,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 125.5, 42000)
    for code, invert in (
        ("MH1", 49.2),
        ("MH2", 48.4),
        ("MH3", 47.9),
        ("MH4", 47.5),
        ("MH5", 47.45),
    ):
        network_assets.create_manhole(store, ACTOR, code, "NE", 3.0, invert + 3.0, invert)
    # Grade 5, trunk-sized: replacement, but hydraulically ample.
    network_assets.create_pipe(store, ACTOR, "POLD", "MH1", "MH2", 600, 100.0, "clay")
    network_events.create_inspection(store, ACTOR, "I1", "POLD", "2026-01-10", "cctv", 5, "sam")
    # Inspection grade 3 but CCTV broken wall: worse grade wins.
    network_assets.create_pipe(store, ACTOR, "PMID", "MH2", "MH3", 375, 80.0, "concrete")
    network_events.create_inspection(store, ACTOR, "I2", "PMID", "2026-01-10", "visual", 3, "sam")
    cctv.create_survey(store, ACTOR, "S1", "PMID", "2026-01-12", 80.0)
    cctv_defects.add_defect(store, ACTOR, "D1", "S1", "BRK", 12.0)
    # Sound but hydraulically deficient at catchment peak DWF.
    network_assets.create_pipe(store, ACTOR, "PNEW", "MH3", "MH4", 225, 60.0, "hdpe")
    network_events.create_inspection(store, ACTOR, "I3", "PNEW", "2026-01-10", "cctv", 1, "sam")
    # No condition evidence at all, and nearly flat.
    network_assets.create_pipe(store, ACTOR, "PUNK", "MH4", "MH5", 300, 50.0, "concrete")


def _record_all(store: Store) -> None:
    for code, pipe in (("C-OLD", "POLD"), ("C-MID", "PMID"), ("C-NEW", "PNEW"), ("C-UNK", "PUNK")):
        rehab_candidates.record_candidate(store, ACTOR, code, pipe, "2026-02-01")


def test_assess_scores_worse_of_inspection_and_cctv(store: Store, seeded: None) -> None:
    mid = rehab_candidate_assessment.assess_pipe(store, "PMID", as_of="2026-02-01")
    assert mid["condition_grade"] == 4
    assert mid["condition_source"] == "both"
    assert mid["evidence"]["latest_inspection_grade"] == 3
    assert mid["evidence"]["latest_cctv_grade"] == 4
    # Condition 26.25, derived criticality 4 -> 15, consequence 3
    # -> 12.5, peak DWF over capacity -> full hydraulic 20.
    assert mid["components"] == {
        "condition": 26.25,
        "criticality": 15.0,
        "consequence": 12.5,
        "hydraulic": 20.0,
    }
    assert mid["score"] == 73.75
    assert mid["band"] == "critical"
    assert mid["recommended_method"] == "lining"
    assert mid["estimated_cost_cents"] == 80 * 70_000
    assert mid["hydraulic"]["peak_dwf_m3d"] == 18900.0
    assert mid["hydraulic"]["peak_utilisation_pct"] > 100
    old = rehab_candidate_assessment.assess_pipe(store, "POLD", as_of="2026-02-01")
    assert old["score"] == 68.75
    assert old["recommended_method"] == "replacement"
    assert old["estimated_cost_cents"] == 100 * 260_000
    assert old["hydraulic_deficiency_pct"] == 0.0


def test_assess_unassessed_and_overrides(store: Store, seeded: None) -> None:
    unknown = rehab_candidate_assessment.assess_pipe(store, "PUNK", as_of="2026-02-01")
    assert unknown["assessed"] is False
    assert unknown["partial"] is True
    assert unknown["condition_source"] == "none"
    assert unknown["components"]["condition"] == 0.0
    assert unknown["hydraulic"]["flat"] is True
    overridden = rehab_candidate_assessment.assess_pipe(
        store, "PNEW", criticality=1, consequence=1, hydraulic_deficiency_pct=0.0
    )
    assert overridden["score"] == 0.0
    assert overridden["criticality_derived"] is False
    assert overridden["hydraulic_derived"] is False
    with pytest.raises(DomainError):
        rehab_candidate_assessment.assess_pipe(store, "PNEW", criticality=6)
    with pytest.raises(DomainError):
        rehab_candidate_assessment.assess_pipe(store, "PNEW", hydraulic_deficiency_pct=101.0)


def test_record_candidate_requires_basis_for_overrides(store: Store, seeded: None) -> None:
    with pytest.raises(DomainError) as exc:
        rehab_candidates.record_candidate(store, ACTOR, "C1", "POLD", "2026-02-01", criticality=5)
    assert exc.value.code == "invalid_input"
    recorded = rehab_candidates.record_candidate(
        store,
        ACTOR,
        "C1",
        "POLD",
        "2026-02-01",
        criticality=5,
        infiltration_l_s=4.0,
        basis="trunk under arterial road",
    )
    assert recorded["criticality"] == 5
    assert recorded["score"] == 73.75  # criticality 20 replaces 15
    assert recorded["components"]["criticality"] == 20.0
    with pytest.raises(DomainError):
        rehab_candidates.record_candidate(store, ACTOR, "C1", "PMID", "2026-02-01")
    with pytest.raises(DomainError):
        # Assessed before its inspection evidence.
        rehab_candidates.record_candidate(store, ACTOR, "C2", "POLD", "2026-01-01")


def test_candidate_ranking_names_unassessed(store: Store, seeded: None) -> None:
    rehab_candidates.record_candidate(store, ACTOR, "C-MID", "PMID", "2026-02-01")
    rehab_candidates.record_candidate(store, ACTOR, "C-OLD", "POLD", "2026-02-01")
    ranking = rehab_candidates.candidate_ranking(store, "NE", as_of="2026-02-02")
    assert [row["pipe_code"] for row in ranking["candidates"]] == ["PMID", "POLD"]
    assert ranking["candidates"][0]["rank"] == 1
    assert ranking["unassessed_pipes"] == ["PNEW", "PUNK"]
    assert ranking["partial"] is True
    assert ranking["by_band"] == {"critical": 1, "high": 1}
    # A newer candidate for the same pipe replaces it in ranking.
    rehab_candidates.record_candidate(
        store, ACTOR, "C-MID2", "PMID", "2026-03-01", criticality=1, basis="regraded"
    )
    refreshed = rehab_candidates.candidate_ranking(store, "NE", as_of="2026-03-02")
    assert refreshed["total_candidates"] == 2
    assert refreshed["candidates"][0]["pipe_code"] == "POLD"


def _programme(store: Store, budget: str = "300000.00") -> dict[str, object]:
    return rehab_programmes.create_programme(
        store,
        ACTOR,
        "PROG",
        "NE",
        "2026 rehab",
        2026,
        budget,
        "2026-01-01",
        "2026-12-31",
        programme_min_score=50.0,
    )


def test_programme_generation_respects_envelope(store: Store, seeded: None) -> None:
    _record_all(store)
    programme = _programme(store)
    assert programme["partial"] is True  # not yet generated
    with pytest.raises(DomainError):
        rehab_programmes.set_programme_status(store, ACTOR, "PROG", "approved")
    generated = rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    # PMID (73.75, $56k) fits; POLD (68.75, $260k) exceeds the
    # remaining $244k and is deferred; the rest score under 50.
    assert [row["pipe_code"] for row in generated["selected"]] == ["PMID"]
    assert [row["pipe_code"] for row in generated["deferred"]] == ["POLD"]
    assert generated["deferred"][0]["reason"] == "over_remaining_envelope"
    assert {row["pipe_code"] for row in generated["excluded"]} == {"PNEW", "PUNK"}
    assert generated["committed_cents"] == 5_600_000
    assert generated["remaining_cents"] == 30_000_000 - 5_600_000
    scheme = rehab_schemes.get_scheme(store, "PROG-PMID")
    assert scheme["status"] == "proposed"
    assert scheme["selected_method"] == "lining"
    assert scheme["options"] == 3
    with pytest.raises(DomainError):
        rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-16")
    approved = rehab_programmes.set_programme_status(store, ACTOR, "PROG", "approved")
    assert approved["status"] == "approved"


def test_programme_generation_excludes_live_scheme(store: Store, seeded: None) -> None:
    _record_all(store)
    rehab_schemes.create_scheme(store, ACTOR, "MANUAL", "C-MID")
    _programme(store, budget="900000.00")
    generated = rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    reasons = {row["pipe_code"]: row["reason"] for row in generated["excluded"]}
    assert reasons["PMID"] == "live_scheme:MANUAL"
    assert [row["pipe_code"] for row in generated["selected"]] == ["POLD"]


def test_method_options_whole_life_and_selection(store: Store, seeded: None) -> None:
    _record_all(store)
    rehab_schemes.create_scheme(store, ACTOR, "SCH", "C-MID")
    with pytest.raises(DomainError):
        # Approval is gated on a selected option.
        rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "approved")
    options = rehab_scheme_options.seed_options(store, ACTOR, "SCH")
    by_method = {row["method"]: row for row in options}
    assert by_method["patch"]["estimated_cost_cents"] == 20 * 26_000
    assert by_method["lining"]["estimated_cost_cents"] == 80 * 70_000
    assert by_method["replacement"]["estimated_cost_cents"] == 80 * 150_000
    # Cheapest per design-life year first: patch 520k/25y.
    assert options[0]["method"] == "patch"
    assert options[0]["cost_per_life_year_cents"] == 20_800
    with pytest.raises(DomainError):
        rehab_scheme_options.seed_options(store, ACTOR, "SCH")
    selected = rehab_scheme_options.select_option(store, ACTOR, "SCH", "replacement")
    assert selected["method"] == "replacement"
    assert selected["estimated_cost_cents"] == 80 * 150_000
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "approved")
    with pytest.raises(DomainError):
        rehab_scheme_options.select_option(store, ACTOR, "SCH", "patch")


def test_scheme_lifecycle_gates(store: Store, seeded: None) -> None:
    _record_all(store)
    _programme(store)
    rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    with pytest.raises(DomainError):
        rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "scheduled")
    rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "approved")
    with pytest.raises(DomainError):
        # No planned dates.
        rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "scheduled")
    with pytest.raises(DomainError):
        # Outside the programme window.
        rehab_schemes.set_scheme_status(
            store,
            ACTOR,
            "PROG-PMID",
            "scheduled",
            planned_start_on="2027-01-05",
            planned_end_on="2027-02-01",
        )
    scheduled = rehab_schemes.set_scheme_status(
        store,
        ACTOR,
        "PROG-PMID",
        "scheduled",
        planned_start_on="2026-04-01",
        planned_end_on="2026-05-01",
    )
    assert scheduled["planned_start_on"] == "2026-04-01"
    with pytest.raises(DomainError):
        rehab_schemes.set_scheme_status(
            store, ACTOR, "PROG-PMID", "delivered", delivered_on="2026-04-20"
        )
    delivered = rehab_schemes.set_scheme_status(
        store, ACTOR, "PROG-PMID", "delivered", delivered_on="2026-04-20", actual_cost="61000.00"
    )
    assert delivered["actual_cost_cents"] == 6_100_000
    assert delivered["cost_variance_pct"] == 8.9
    with pytest.raises(DomainError):
        # No passing verification yet.
        rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "verified")


def _delivered(store: Store) -> None:
    _record_all(store)
    _programme(store)
    rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "approved")
    rehab_schemes.set_scheme_status(
        store,
        ACTOR,
        "PROG-PMID",
        "scheduled",
        planned_start_on="2026-04-01",
        planned_end_on="2026-05-01",
    )
    rehab_schemes.set_scheme_status(
        store, ACTOR, "PROG-PMID", "delivered", delivered_on="2026-04-20", actual_cost="61000.00"
    )


def test_verification_pass_and_fail(store: Store, seeded: None) -> None:
    _delivered(store)
    watch = rehab_benefit_reports.rehab_watchlist(store, "NE", as_of="2026-04-21")
    assert watch["schemes"][0]["reasons"] == ["delivered_unverified"]
    failing = rehab_benefits.record_verification(
        store, ACTOR, "V1", "PROG-PMID", "2026-04-25", "cctv", 3, inspector="sam"
    )
    assert failing["passed"] is False
    assert failing["grade_improvement"] == 1
    with pytest.raises(DomainError):
        rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "verified")
    passing = rehab_benefits.record_verification(
        store, ACTOR, "V2", "PROG-PMID", "2026-05-02", "cctv", 2, infiltration_l_s=1.0
    )
    assert passing["passed"] is True
    verified = rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "verified")
    assert verified["verified_on"] == "2026-05-02"
    assert len(rehab_benefits.list_verifications(store, "PROG-PMID")) == 2


def test_benefit_tracking_with_stated_basis(store: Store, seeded: None) -> None:
    _delivered(store)
    with pytest.raises(DomainError):
        # Benefit before verification is refused.
        rehab_benefits.record_benefit(store, ACTOR, "B0", "PROG-PMID", "2026-04-21", 4.0, 1.0)
    rehab_benefits.record_verification(store, ACTOR, "V1", "PROG-PMID", "2026-05-02", "cctv", 2)
    rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "verified")
    benefit = rehab_benefits.record_benefit(
        store, ACTOR, "B1", "PROG-PMID", "2026-06-01", 4.0, 1.0, horizon_years=25.0
    )
    assert benefit["infiltration_reduction_l_s"] == 3.0
    assert benefit["infiltration_reduction_pct"] == 75.0
    assert benefit["infiltration_reduction_m3_year"] == 94672.8
    # (0.05 - 0.004)/km-year over 0.08 km and 25 years.
    assert benefit["collapses_avoided"] == 0.092
    assert "hazard grade 4 0.05/km-year" in benefit["basis"]
    # A second measurement replaces, not adds to, the summary.
    rehab_benefits.record_benefit(store, ACTOR, "B2", "PROG-PMID", "2026-09-01", 4.0, 0.5)
    summary = rehab_benefit_reports.benefit_summary(store, catchment_code="NE")
    assert summary["measurements"] == 2
    assert summary["schemes"] == 1
    assert summary["infiltration_reduction_l_s"] == 3.5
    assert summary["collapses_avoided"] == 0.092
    estimate = rehab_benefits.collapses_avoided_estimate(2, 4, 100.0, 25.0)
    assert estimate["collapses_avoided"] == 0.0


def test_rehab_reports(store: Store, seeded: None) -> None:
    _delivered(store)
    rehab_benefits.record_verification(store, ACTOR, "V1", "PROG-PMID", "2026-05-02", "cctv", 1)
    rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PMID", "verified")
    rehab_benefits.record_benefit(store, ACTOR, "B1", "PROG-PMID", "2026-06-01", 4.0, 1.0)
    summary = rehab_benefit_reports.rehab_summary(store, "NE", "2026-01-01", "2026-12-31")
    assert summary["by_status"] == {"verified": 1}
    assert summary["benefit_schemes_in_window"] == 1
    assert summary["infiltration_reduction_m3_year"] == 94672.8
    assert summary["partial"] is False
    trend = rehab_benefit_reports.rehab_trend(store, "NE")
    assert trend["months"] == [
        {"month": "2026-06", "measurements": 1, "infiltration_reduction_m3_year": 94672.8}
    ]
    compared = rehab_benefit_reports.rehab_compare(store, "2026-01-01", "2026-12-31")
    assert compared["best_catchment"] == "NE"
    assert compared["catchments"][0]["plant_code"] == "NORTH"
    empty = rehab_benefit_reports.rehab_compare(store, "2025-01-01", "2025-12-31")
    assert empty["partial"] is True
    assert empty["best_catchment"] is None
