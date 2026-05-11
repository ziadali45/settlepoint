"""Edge and refusal paths for rehabilitation prioritisation."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import cctv, network, network_assets, network_overflows, rehab, rehab_candidates
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]


def seed_catchment(store: Store, code: str, population: int) -> Row:
    return network.create_catchment(store, ACTOR, code, "NORTH", code, 100.0, population)


def seed_pipe(
    store: Store,
    code: str,
    catchment: str,
    diameter: int,
    length: float = 50.0,
    material: str = "concrete",
    upstream_invert: float = 49.0,
    downstream_invert: float = 48.0,
) -> Row:
    network_assets.create_manhole(
        store, ACTOR, f"{code}U", catchment, 3.0, upstream_invert + 3.0, upstream_invert
    )
    network_assets.create_manhole(
        store, ACTOR, f"{code}D", catchment, 3.0, downstream_invert + 3.0, downstream_invert
    )
    return network_assets.create_pipe(
        store, ACTOR, code, f"{code}U", f"{code}D", diameter, length, material
    )


@pytest.fixture()
def catchments(store: Store, plant: Row) -> None:
    seed_catchment(store, "SMALL", 100)
    seed_catchment(store, "MID", 6000)
    seed_catchment(store, "BIG", 60000)


def test_score_pipe_beyond_cost_bands_and_budget_type(store: Store, catchments: None) -> None:
    # A diameter past every stated band prices at the top band,
    # while diameter points stay capped at the 1500 mm share.
    row = {
        "code": "PTRUNK",
        "catchment_code": "SMALL",
        "diameter_mm": 12000,
        "length_m": 10.0,
        "material": "unlisted",
        "installed_on": None,
        "latest_grade": None,
        "last_inspected_on": None,
        "inspections": 0,
        "catchment_overflows": 0,
    }
    scored = rehab.score_pipe(row, 2026)
    assert scored["estimated_cost_cents"] == 10 * 220_000
    assert scored["components"]["diameter"] == 10.0
    # Unknown material takes the middle vulnerability, unassessed
    # and undated pipes score nothing for condition or age.
    assert scored["components"]["material"] == 7.5
    assert scored["components"]["condition"] == 0.0
    assert scored["components"]["age"] == 0.0
    assert scored["score"] == 17.5
    assert scored["band"] == "low"
    assert scored["assessed"] is False
    assert scored["age_years"] is None
    # Budgets are whole cents: bool, float and text all refused.
    for budget in (True, 100.5, "10000"):
        with pytest.raises(DomainError) as refused:
            rehab.rehab_programme(store, budget)  # type: ignore[arg-type]
        assert refused.value.code == "invalid_input"
        assert "whole number of cents" in str(refused.value)


def test_candidate_cost_beyond_diameter_bands() -> None:
    assert rehab_candidates.cost_per_metre_cents("patch", 12000) == 65_000
    assert rehab_candidates.cost_per_metre_cents("lining", 12000) == 220_000
    assert rehab_candidates.cost_per_metre_cents("replacement", 12000) == 480_000
    # Band edges themselves still price in their own band.
    assert rehab_candidates.cost_per_metre_cents("lining", 900) == 120_000
    assert rehab_candidates.cost_per_metre_cents("lining", 901) == 220_000


def test_derived_criticality_and_consequence_bands(store: Store, catchments: None) -> None:
    seed_pipe(store, "P900", "SMALL", 900)
    seed_pipe(store, "P375", "SMALL", 375)
    seed_pipe(store, "P225", "SMALL", 225)
    seed_pipe(store, "P150", "SMALL", 150)
    seed_pipe(store, "PMID", "MID", 150)
    seed_pipe(store, "PBIG", "BIG", 150)
    expected = {
        # Trunk diameter alone is criticality/consequence 5.
        "P900": (5, 5),
        "P375": (3, 3),
        "P225": (2, 2),
        # Small bore in a small catchment: lowest on both scales.
        "P150": (1, 1),
        # Served population lifts criticality, not consequence.
        "PMID": (3, 1),
        "PBIG": (5, 1),
    }
    for code, (criticality, consequence) in expected.items():
        assessed = rehab_candidates.assess_pipe(store, code, as_of="2026-02-01")
        assert assessed["criticality"] == criticality, code
        assert assessed["consequence"] == consequence, code
        assert assessed["criticality_derived"] is True
        assert assessed["consequence_derived"] is True
        assert assessed["catchment_overflows"] == 0


def test_overflow_history_lifts_consequence(store: Store, catchments: None) -> None:
    seed_pipe(store, "P225", "SMALL", 225)
    before = rehab_candidates.assess_pipe(store, "P225", as_of="2026-02-01")
    assert before["consequence"] == 2
    assert before["catchment_overflows"] == 0
    for index in range(5):
        network_overflows.create_overflow(
            store,
            ACTOR,
            f"OV{index}",
            "SMALL",
            f"2026-01-1{index}T10:00:00Z",
            "blockage",
            estimated_volume_m3=10.0,
            ended_at=f"2026-01-1{index}T12:00:00Z",
        )
    after = rehab_candidates.assess_pipe(store, "P225", as_of="2026-02-01")
    # Five closed overflows lift consequence one grade, capped at 5.
    assert after["catchment_overflows"] == 5
    assert after["consequence"] == 3
    assert after["components"]["consequence"] == 12.5
    assert after["score"] > before["score"]


def test_adverse_gradient_is_wholly_deficient(store: Store, catchments: None) -> None:
    # Registration refuses an uphill pipe outright...
    network_assets.create_manhole(store, ACTOR, "PUPU", "SMALL", 3.0, 50.0, 47.0)
    network_assets.create_manhole(store, ACTOR, "PUPD", "SMALL", 3.0, 51.0, 48.0)
    with pytest.raises(DomainError) as uphill:
        network_assets.create_pipe(store, ACTOR, "PUP", "PUPU", "PUPD", 300, 50.0, "concrete")
    assert uphill.value.code == "conflict"
    # ...so the deficiency guard is exercised on the public
    # hydraulic calculation with a level (zero-gradient) pipe row,
    # as a legacy record could still present one.
    pipe = {
        "catchment_code": "SMALL",
        "gradient_pct": 0.0,
        "diameter_mm": 300,
        "material": "concrete",
    }
    hydraulic = rehab_candidates.hydraulic_deficiency(store, pipe)
    assert hydraulic["capacity_m3d"] == 0.0
    assert hydraulic["peak_utilisation_pct"] is None
    assert hydraulic["deficiency_pct"] == 100.0
    assert hydraulic["flat"] is True
    # Peak DWF for 100 people: 100 x 150 L/day x peak factor 3.
    assert hydraulic["peak_dwf_m3d"] == 45.0
    assert hydraulic["population_equivalent"] == 100


def test_cctv_only_condition_evidence(store: Store, catchments: None) -> None:
    seed_pipe(store, "PCCTV", "SMALL", 375, length=80.0)
    cctv.create_survey(store, ACTOR, "S1", "PCCTV", "2026-01-12", 80.0)
    cctv.add_defect(store, ACTOR, "D1", "S1", "BRK", 12.0)
    assessed = rehab_candidates.assess_pipe(store, "PCCTV", as_of="2026-02-01")
    # No pipe inspection exists, so CCTV alone carries the grade.
    assert assessed["condition_grade"] == 4
    assert assessed["condition_source"] == "cctv"
    assert assessed["evidence"]["latest_inspection_code"] is None
    assert assessed["evidence"]["latest_cctv_code"] == "S1"
    assert assessed["evidence"]["latest_cctv_grade"] == 4
    assert assessed["assessed"] is True
    assert assessed["recommended_method"] == "lining"


def test_candidate_refused_for_decommissioned_catchment(store: Store, catchments: None) -> None:
    seed_pipe(store, "POLD", "SMALL", 300)
    network.set_catchment_status(store, ACTOR, "SMALL", "decommissioned")
    with pytest.raises(DomainError) as refused:
        rehab_candidates.record_candidate(store, ACTOR, "C1", "POLD", "2026-02-01")
    assert refused.value.code == "conflict"
    assert "SMALL is decommissioned" in str(refused.value)
    assert rehab_candidates.list_candidates(store, catchment_code="SMALL") == []
