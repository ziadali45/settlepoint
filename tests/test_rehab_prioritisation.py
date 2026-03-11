"""Rehabilitation prioritisation: candidates, programmes, schemes, benefit."""

from __future__ import annotations

import pytest

from settlepoint import cctv, network, network_assets, network_events, rehab_candidates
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
    cctv.add_defect(store, ACTOR, "D1", "S1", "BRK", 12.0)
    # Sound but hydraulically deficient at catchment peak DWF.
    network_assets.create_pipe(store, ACTOR, "PNEW", "MH3", "MH4", 225, 60.0, "hdpe")
    network_events.create_inspection(store, ACTOR, "I3", "PNEW", "2026-01-10", "cctv", 1, "sam")
    # No condition evidence at all, and nearly flat.
    network_assets.create_pipe(store, ACTOR, "PUNK", "MH4", "MH5", 300, 50.0, "concrete")


def _record_all(store: Store) -> None:
    for code, pipe in (("C-OLD", "POLD"), ("C-MID", "PMID"), ("C-NEW", "PNEW"), ("C-UNK", "PUNK")):
        rehab_candidates.record_candidate(store, ACTOR, code, pipe, "2026-02-01")


def test_assess_scores_worse_of_inspection_and_cctv(store: Store, seeded: None) -> None:
    mid = rehab_candidates.assess_pipe(store, "PMID", as_of="2026-02-01")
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
    old = rehab_candidates.assess_pipe(store, "POLD", as_of="2026-02-01")
    assert old["score"] == 68.75
    assert old["recommended_method"] == "replacement"
    assert old["estimated_cost_cents"] == 100 * 260_000
    assert old["hydraulic_deficiency_pct"] == 0.0


def test_assess_unassessed_and_overrides(store: Store, seeded: None) -> None:
    unknown = rehab_candidates.assess_pipe(store, "PUNK", as_of="2026-02-01")
    assert unknown["assessed"] is False
    assert unknown["partial"] is True
    assert unknown["condition_source"] == "none"
    assert unknown["components"]["condition"] == 0.0
    assert unknown["hydraulic"]["flat"] is True
    overridden = rehab_candidates.assess_pipe(
        store, "PNEW", criticality=1, consequence=1, hydraulic_deficiency_pct=0.0
    )
    assert overridden["score"] == 0.0
    assert overridden["criticality_derived"] is False
    assert overridden["hydraulic_derived"] is False
    with pytest.raises(DomainError):
        rehab_candidates.assess_pipe(store, "PNEW", criticality=6)
    with pytest.raises(DomainError):
        rehab_candidates.assess_pipe(store, "PNEW", hydraulic_deficiency_pct=101.0)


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
