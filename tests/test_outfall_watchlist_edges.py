"""Outfall watchlist and compliance verdicts below the consent floors."""

from __future__ import annotations

from settlepoint import outfall_inspections, outfall_plume, outfall_reports
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_outfall import seed_inspection, seed_outfall


def test_watchlist_below_consent_partial_and_healthy(
    store: Store, plant: dict[str, object]
) -> None:
    seed_outfall(store)
    seed_outfall(store, code="OF2")
    # OF1 is healthy and recently inspected: no watch reasons at all.
    seed_inspection(store, ports_blocked=4)
    outfall_plume.create_observation(
        store, ACTOR, "PL1", "OF1", "2026-03-10", "ebb", "dye_tracer", 150.0
    )
    # OF2: half the diffuser reached, 6 of 20 blocked (70% available
    # against the 80% floor) and dilution 80 against a 100 consent.
    outfall_inspections.create_inspection(
        store, ACTOR, "INSP2", "OF2", "2026-03-01", "rov", "Dive Co", 20, 6
    )
    outfall_plume.create_observation(
        store, ACTOR, "PL2", "OF2", "2026-03-10", "ebb", "dye_tracer", 80.0
    )
    watch = outfall_reports.outfall_watchlist(store, "2026-03-31")
    assert [row["outfall_code"] for row in watch["outfalls"]] == ["OF2"]
    entry = watch["outfalls"][0]
    assert entry["reasons"] == [
        "port_availability_below_consent",
        "dilution_below_consent",
        "latest_inspection_partial_coverage",
    ]
    assert entry["latest_port_availability_pct"] == 70.0
    assert entry["latest_dilution_ratio_to_consent"] == 0.8
    # Inspected 2026-03-01 on a 180-day interval: not yet overdue.
    assert entry["next_inspection_due_on"] == "2026-08-28"
    assert entry["compliant"] is False


def test_compliance_full_inspection_below_floor(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    # Full coverage but 12 of 40 blocked: 70% against the 80% floor.
    seed_inspection(store, ports_blocked=12)
    outfall_plume.create_observation(
        store, ACTOR, "PL1", "OF1", "2026-03-10", "ebb", "dye_tracer", 150.0
    )
    verdict = outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")
    assert verdict["latest_port_availability_pct"] == 70.0
    assert verdict["latest_coverage_pct"] == 100.0
    assert verdict["problems"] == ["port_availability_below_consent"]
    assert verdict["compliant"] is False
    assert verdict["partial"] is False
