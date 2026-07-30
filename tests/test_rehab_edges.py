"""Edge and refusal paths for rehabilitation prioritisation."""

from __future__ import annotations

import pytest

from settlepoint import (
    cctv,
    cctv_defects,
    network,
    network_assets,
    network_events,
    network_overflows,
    rehab,
    rehab_benefit_reports,
    rehab_benefits,
    rehab_candidate_assessment,
    rehab_candidates,
    rehab_programmes,
    rehab_scheme_options,
    rehab_schemes,
    rehab_scoring,
)
from tests.conftest import ACTOR, DomainError, Row, Store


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
    assert rehab_scoring.cost_per_metre_cents("patch", 12000) == 65_000
    assert rehab_scoring.cost_per_metre_cents("lining", 12000) == 220_000
    assert rehab_scoring.cost_per_metre_cents("replacement", 12000) == 480_000
    # Band edges themselves still price in their own band.
    assert rehab_scoring.cost_per_metre_cents("lining", 900) == 120_000
    assert rehab_scoring.cost_per_metre_cents("lining", 901) == 220_000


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
        assessed = rehab_candidate_assessment.assess_pipe(store, code, as_of="2026-02-01")
        assert assessed["criticality"] == criticality, code
        assert assessed["consequence"] == consequence, code
        assert assessed["criticality_derived"] is True
        assert assessed["consequence_derived"] is True
        assert assessed["catchment_overflows"] == 0


def test_overflow_history_lifts_consequence(store: Store, catchments: None) -> None:
    seed_pipe(store, "P225", "SMALL", 225)
    before = rehab_candidate_assessment.assess_pipe(store, "P225", as_of="2026-02-01")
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
    after = rehab_candidate_assessment.assess_pipe(store, "P225", as_of="2026-02-01")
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
    hydraulic = rehab_candidate_assessment.hydraulic_deficiency(store, pipe)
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
    cctv_defects.add_defect(store, ACTOR, "D1", "S1", "BRK", 12.0)
    assessed = rehab_candidate_assessment.assess_pipe(store, "PCCTV", as_of="2026-02-01")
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


def seed_candidate(store: Store, code: str, pipe: str) -> Row:
    return rehab_candidates.record_candidate(store, ACTOR, code, pipe, "2026-02-01")


def seed_programme(store: Store, code: str = "PROG", catchment: str = "SMALL") -> Row:
    return rehab_programmes.create_programme(
        store,
        ACTOR,
        code,
        catchment,
        "2026 rehab",
        2026,
        "900000.00",
        "2026-01-01",
        "2026-12-31",
        programme_min_score=0.0,
    )


def test_scheme_creation_refusals(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    seed_pipe(store, "PB", "SMALL", 375)
    seed_candidate(store, "CA", "PA")
    seed_candidate(store, "CB", "PB")
    seed_programme(store, catchment="MID")
    with pytest.raises(DomainError) as wrong_catchment:
        rehab_schemes.create_scheme(store, ACTOR, "SCH1", "CA", programme_code="PROG")
    assert wrong_catchment.value.code == "conflict"
    assert "different catchment" in str(wrong_catchment.value)
    scheme = rehab_schemes.create_scheme(store, ACTOR, "SCH1", "CA")
    assert scheme["status"] == "proposed"
    with pytest.raises(DomainError) as live:
        rehab_schemes.create_scheme(store, ACTOR, "SCH2", "CA")
    assert live.value.code == "conflict"
    assert "already has live scheme SCH1" in str(live.value)
    # Once SCH1 is terminal its code still cannot be reused.
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH1", "cancelled")
    with pytest.raises(DomainError) as duplicate_code:
        rehab_schemes.create_scheme(store, ACTOR, "SCH1", "CB")
    assert duplicate_code.value.code == "duplicate"


def test_scheme_option_refusals(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    seed_candidate(store, "CA", "PA")
    rehab_schemes.create_scheme(store, ACTOR, "SCH", "CA")
    with pytest.raises(DomainError) as capacity:
        rehab_scheme_options.add_option(
            store, ACTOR, "SCH", "lining", "50000.00", 50, capacity_change_pct=501.0
        )
    assert capacity.value.code == "invalid_input"
    assert "between -90 and 500" in str(capacity.value)
    options = rehab_scheme_options.add_option(store, ACTOR, "SCH", "lining", "50000.00", 50)
    assert [row["method"] for row in options] == ["lining"]
    with pytest.raises(DomainError) as duplicate_method:
        rehab_scheme_options.add_option(store, ACTOR, "SCH", "lining", "51000.00", 50)
    assert duplicate_method.value.code == "conflict"
    assert "already has a lining option" in str(duplicate_method.value)
    with pytest.raises(DomainError) as missing:
        rehab_scheme_options.select_option(store, ACTOR, "SCH", "patch")
    assert missing.value.code == "conflict"
    assert "no patch option" in str(missing.value)
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "cancelled")
    with pytest.raises(DomainError) as seed_terminal:
        rehab_scheme_options.seed_options(store, ACTOR, "SCH")
    assert seed_terminal.value.code == "conflict"
    assert "SCH is cancelled" in str(seed_terminal.value)
    with pytest.raises(DomainError) as add_terminal:
        rehab_scheme_options.add_option(store, ACTOR, "SCH", "patch", "10000.00", 25)
    assert add_terminal.value.code == "conflict"
    assert "SCH is cancelled" in str(add_terminal.value)


def test_scheme_schedule_and_delivery_gates(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    seed_candidate(store, "CA", "PA")
    # No programme: scheduling answers to its own dates only.
    rehab_schemes.create_scheme(store, ACTOR, "SCH", "CA")
    rehab_scheme_options.seed_options(store, ACTOR, "SCH")
    rehab_scheme_options.select_option(store, ACTOR, "SCH", "lining")
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "approved")
    with pytest.raises(DomainError) as backwards:
        rehab_schemes.set_scheme_status(
            store,
            ACTOR,
            "SCH",
            "scheduled",
            planned_start_on="2026-05-01",
            planned_end_on="2026-04-01",
        )
    assert backwards.value.code == "invalid_input"
    assert "planned_end_on" in str(backwards.value)
    scheduled = rehab_schemes.set_scheme_status(
        store, ACTOR, "SCH", "scheduled", planned_start_on="2026-04-01", planned_end_on="2026-05-01"
    )
    assert scheduled["programme_code"] is None
    assert scheduled["planned_start_on"] == "2026-04-01"
    with pytest.raises(DomainError) as no_date:
        rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "delivered", actual_cost="50000.00")
    assert no_date.value.code == "invalid_input"
    assert "delivered date" in str(no_date.value)
    with pytest.raises(DomainError) as early:
        rehab_schemes.set_scheme_status(
            store, ACTOR, "SCH", "delivered", delivered_on="2026-03-31", actual_cost="50000.00"
        )
    assert early.value.code == "invalid_input"
    assert "planned start" in str(early.value)
    delivered = rehab_schemes.set_scheme_status(
        store, ACTOR, "SCH", "delivered", delivered_on="2026-04-01", actual_cost="50000.00"
    )
    assert delivered["status"] == "delivered"
    assert delivered["delivered_on"] == "2026-04-01"


def test_programme_creation_refusals(store: Store, catchments: None) -> None:
    with pytest.raises(DomainError) as backwards:
        rehab_programmes.create_programme(
            store, ACTOR, "P1", "SMALL", "Backwards", 2026, "1000.00", "2026-12-31", "2026-01-01"
        )
    assert backwards.value.code == "invalid_input"
    assert "ends_on" in str(backwards.value)
    with pytest.raises(DomainError) as min_score:
        rehab_programmes.create_programme(
            store,
            ACTOR,
            "P1",
            "SMALL",
            "Too strict",
            2026,
            "1000.00",
            "2026-01-01",
            "2026-12-31",
            programme_min_score=100.1,
        )
    assert min_score.value.code == "invalid_input"
    assert "min_score" in str(min_score.value)
    network.set_catchment_status(store, ACTOR, "SMALL", "decommissioned")
    with pytest.raises(DomainError) as decommissioned:
        seed_programme(store)
    assert decommissioned.value.code == "conflict"
    assert "SMALL is decommissioned" in str(decommissioned.value)
    assert rehab_programmes.list_programmes(store, catchment_code="SMALL") == []


def test_programme_generation_window_and_state(store: Store, catchments: None) -> None:
    seed_programme(store)
    with pytest.raises(DomainError) as outside:
        rehab_programmes.generate_programme(store, ACTOR, "PROG", "2027-01-15")
    assert outside.value.code == "invalid_input"
    assert "outside the programme window" in str(outside.value)
    cancelled = rehab_programmes.set_programme_status(store, ACTOR, "PROG", "cancelled")
    assert cancelled["status"] == "cancelled"
    with pytest.raises(DomainError) as not_draft:
        rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    assert not_draft.value.code == "conflict"
    assert "only a draft programme" in str(not_draft.value)


def test_programme_completion_needs_terminal_schemes(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    seed_candidate(store, "CA", "PA")
    seed_programme(store)
    generated = rehab_programmes.generate_programme(store, ACTOR, "PROG", "2026-02-15")
    assert generated["selected_count"] == 1
    rehab_programmes.set_programme_status(store, ACTOR, "PROG", "approved")
    rehab_programmes.set_programme_status(store, ACTOR, "PROG", "active")
    with pytest.raises(DomainError) as live:
        rehab_programmes.set_programme_status(store, ACTOR, "PROG", "complete")
    assert live.value.code == "conflict"
    assert "not yet verified, rejected or cancelled" in str(live.value)
    # Cancelling the only scheme lets the programme complete.
    rehab_schemes.set_scheme_status(store, ACTOR, "PROG-PA", "cancelled")
    completed = rehab_programmes.set_programme_status(store, ACTOR, "PROG", "complete")
    assert completed["status"] == "complete"
    assert completed["partial"] is False


def deliver_scheme(store: Store, code: str, pipe: str, grade: int | None = 4) -> Row:
    if grade is not None:
        network_events.create_inspection(
            store, ACTOR, f"I-{pipe}", pipe, "2026-01-10", "cctv", grade, "sam"
        )
    seed_candidate(store, f"C-{pipe}", pipe)
    rehab_schemes.create_scheme(store, ACTOR, code, f"C-{pipe}")
    rehab_scheme_options.seed_options(store, ACTOR, code)
    rehab_scheme_options.select_option(store, ACTOR, code, "lining")
    rehab_schemes.set_scheme_status(store, ACTOR, code, "approved")
    rehab_schemes.set_scheme_status(
        store, ACTOR, code, "scheduled", planned_start_on="2026-04-01", planned_end_on="2026-05-01"
    )
    return rehab_schemes.set_scheme_status(
        store, ACTOR, code, "delivered", delivered_on="2026-04-20", actual_cost="50000.00"
    )


def verify_scheme(store: Store, code: str) -> Row:
    rehab_benefits.record_verification(store, ACTOR, f"V-{code}", code, "2026-05-02", "cctv", 2)
    return rehab_schemes.set_scheme_status(store, ACTOR, code, "verified")


def test_verification_refusals(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    seed_candidate(store, "CA", "PA")
    rehab_schemes.create_scheme(store, ACTOR, "SCH", "CA")
    with pytest.raises(DomainError) as not_delivered:
        rehab_benefits.record_verification(store, ACTOR, "V1", "SCH", "2026-05-02", "cctv", 2)
    assert not_delivered.value.code == "conflict"
    assert "only a delivered scheme" in str(not_delivered.value)
    seed_pipe(store, "PB", "SMALL", 375)
    deliver_scheme(store, "SCHB", "PB")
    with pytest.raises(DomainError) as before_delivery:
        rehab_benefits.record_verification(store, ACTOR, "V1", "SCHB", "2026-04-19", "cctv", 2)
    assert before_delivery.value.code == "invalid_input"
    assert "verified_on" in str(before_delivery.value)
    recorded = rehab_benefits.record_verification(
        store, ACTOR, "V1", "SCHB", "2026-04-20", "cctv", 2
    )
    assert recorded["passed"] is True
    assert recorded["grade_improvement"] == 2
    with pytest.raises(DomainError) as duplicate_code:
        rehab_benefits.record_verification(store, ACTOR, "V1", "SCHB", "2026-04-21", "cctv", 1)
    assert duplicate_code.value.code == "duplicate"


def test_benefit_refusals_and_caller_basis(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    deliver_scheme(store, "SCH", "PA")
    verify_scheme(store, "SCH")
    with pytest.raises(DomainError) as horizon:
        rehab_benefits.record_benefit(
            store, ACTOR, "B1", "SCH", "2026-06-01", 4.0, 1.0, horizon_years=100.1
        )
    assert horizon.value.code == "invalid_input"
    assert "horizon_years" in str(horizon.value)
    with pytest.raises(DomainError) as before_verified:
        rehab_benefits.record_benefit(store, ACTOR, "B1", "SCH", "2026-05-01", 4.0, 1.0)
    assert before_verified.value.code == "invalid_input"
    assert "measured_on" in str(before_verified.value)
    benefit = rehab_benefits.record_benefit(
        store, ACTOR, "B1", "SCH", "2026-06-01", 4.0, 1.0, basis="flow survey June 2026"
    )
    # Caller basis is appended to the stated hazard basis.
    assert benefit["basis"].startswith("hazard grade 4 0.05/km-year")
    assert benefit["basis"].endswith("; flow survey June 2026")
    assert benefit["infiltration_reduction_l_s"] == 3.0
    with pytest.raises(DomainError) as duplicate_code:
        rehab_benefits.record_benefit(store, ACTOR, "B1", "SCH", "2026-07-01", 4.0, 0.5)
    assert duplicate_code.value.code == "duplicate"


def test_benefit_needs_pre_rehab_grade(store: Store, catchments: None) -> None:
    seed_pipe(store, "PA", "SMALL", 375)
    delivered = deliver_scheme(store, "SCH", "PA", grade=None)
    assert delivered["pre_condition_grade"] is None
    verification = rehab_benefits.record_verification(
        store, ACTOR, "V1", "SCH", "2026-05-02", "cctv", 2
    )
    # No pre grade: a sound post grade passes, improvement unknown.
    assert verification["passed"] is True
    assert verification["grade_improvement"] is None
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH", "verified")
    with pytest.raises(DomainError) as no_pre_grade:
        rehab_benefits.record_benefit(store, ACTOR, "B1", "SCH", "2026-06-01", 4.0, 1.0)
    assert no_pre_grade.value.code == "conflict"
    assert "no pre-rehab grade" in str(no_pre_grade.value)


def test_watchlist_names_each_stuck_reason(store: Store, catchments: None) -> None:
    for pipe in ("PA", "PB", "PC", "PD"):
        seed_pipe(store, pipe, "SMALL", 375)
    # Delivered but never verified.
    deliver_scheme(store, "SCH-A", "PA")
    # Proposed with no method option selected.
    seed_candidate(store, "C-PB", "PB")
    rehab_schemes.create_scheme(store, ACTOR, "SCH-B", "C-PB")
    # Scheduled past its planned end.
    seed_candidate(store, "C-PC", "PC")
    rehab_schemes.create_scheme(store, ACTOR, "SCH-C", "C-PC")
    rehab_scheme_options.seed_options(store, ACTOR, "SCH-C")
    rehab_scheme_options.select_option(store, ACTOR, "SCH-C", "lining")
    rehab_schemes.set_scheme_status(store, ACTOR, "SCH-C", "approved")
    rehab_schemes.set_scheme_status(
        store,
        ACTOR,
        "SCH-C",
        "scheduled",
        planned_start_on="2026-04-01",
        planned_end_on="2026-05-01",
    )
    # Proposed with a selected option: nothing is stuck.
    seed_candidate(store, "C-PD", "PD")
    rehab_schemes.create_scheme(store, ACTOR, "SCH-D", "C-PD")
    rehab_scheme_options.seed_options(store, ACTOR, "SCH-D")
    rehab_scheme_options.select_option(store, ACTOR, "SCH-D", "lining")
    watch = rehab_benefit_reports.rehab_watchlist(store, "SMALL", as_of="2026-06-01")
    reasons = {entry["scheme_code"]: entry["reasons"] for entry in watch["schemes"]}
    assert reasons == {
        "SCH-A": ["delivered_unverified"],
        "SCH-B": ["no_selected_option"],
        "SCH-C": ["past_planned_end"],
    }
    assert watch["partial"] is False
    # Before the planned end, SCH-C is not yet stuck.
    earlier = rehab_benefit_reports.rehab_watchlist(store, "SMALL", as_of="2026-04-15")
    earlier_codes = {entry["scheme_code"] for entry in earlier["schemes"]}
    assert earlier_codes == {"SCH-A", "SCH-B"}
