"""Outfall compliance summaries, trend, due lists and watchlist."""

from __future__ import annotations

from settlepoint import outfall, outfall_plume, outfall_reports, outfall_tide, plants
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_outfall import seed_inspection, seed_outfall


def seed_plume(store: Store, code: str, observed_on: str, dilution: float) -> None:
    outfall_plume.create_observation(
        store, ACTOR, code, "OF1", observed_on, "ebb", "dye_tracer", dilution
    )


def test_compliance_needs_both_verdicts(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    empty = outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")
    assert empty["compliant"] is False
    assert empty["partial"] is True
    assert empty["problems"] == ["never_inspected", "no_plume_observation"]
    seed_inspection(store, ports_blocked=4)
    only_inspection = outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")
    assert only_inspection["latest_port_availability_pct"] == 90.0
    assert only_inspection["problems"] == ["no_plume_observation"]
    seed_plume(store, "PL1", "2026-03-10", 150.0)
    verdict = outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")
    assert verdict["compliant"] is True
    assert verdict["partial"] is False
    assert verdict["latest_dilution_ratio_to_consent"] == 1.5
    assert verdict["consent_ref"] == "EPR/2026/001"
    seed_plume(store, "PL2", "2026-04-10", 60.0)
    breached = outfall_reports.outfall_compliance(store, "OF1", "2026-04-30")
    assert breached["compliant"] is False
    assert breached["problems"] == ["dilution_below_consent"]
    assert breached["dilution_breaches"] == 1
    # As-of before the breach still answers with the March verdict.
    assert outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")["compliant"] is True


def test_partial_inspection_cannot_clear_floor(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    seed_inspection(store, ports_inspected=20, ports_blocked=0)
    seed_plume(store, "PL1", "2026-03-10", 150.0)
    verdict = outfall_reports.outfall_compliance(store, "OF1", "2026-03-31")
    assert verdict["latest_port_availability_pct"] == 100.0
    assert verdict["latest_coverage_pct"] == 50.0
    assert verdict["compliant"] is False
    assert verdict["problems"] == ["latest_inspection_partial_coverage"]


def test_summary_trend_and_compare(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    seed_inspection(store, ports_blocked=4)
    seed_inspection(store, code="INSP2", inspected_on="2026-04-01", ports_blocked=12)
    seed_plume(store, "PL1", "2026-03-10", 150.0)
    seed_plume(store, "PL2", "2026-04-10", 50.0)
    window = outfall_tide.create_window(
        store, ACTOR, "TW1", "OF1", "2026-03-05T02:00:00Z", "2026-03-05T08:00:00Z", "ebb", 6000.0
    )
    outfall_tide.set_window_status(
        store, ACTOR, str(window["code"]), "complete", window_actual_volume_m3=5400.0
    )
    summary = outfall_reports.outfall_summary(store, "NORTH", "2026-03-01", "2026-04-30")
    assert summary["outfalls"] == 1
    assert summary["inspections"] == 2
    assert summary["mean_port_availability_pct"] == 80.0
    assert summary["min_port_availability_pct"] == 70.0
    assert summary["inspections_below_consent"] == 1
    assert summary["mean_dilution_ratio"] == 1.0
    assert summary["min_dilution_ratio"] == 0.5
    assert summary["dilution_breaches"] == 1
    assert summary["tide_windows_complete"] == 1
    assert summary["mean_tide_utilisation_pct"] == 90.0
    assert summary["partial"] is False
    trend = outfall_reports.outfall_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["mean_dilution_ratio"] == 1.5
    assert trend["months"][1]["dilution_breaches"] == 1
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    compared = outfall_reports.outfall_compare(store, "2026-03-01", "2026-04-30")
    assert compared["best_plant"] == "NORTH"
    assert compared["partial"] is True
    march = outfall_reports.outfall_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert march["inspections"] == 1
    assert march["dilution_breaches"] == 0


def test_due_and_watchlist(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    seed_outfall(store, code="OF2")
    seed_inspection(store, ports_blocked=7)
    seed_plume(store, "PL1", "2026-03-10", 110.0)
    due = outfall_reports.due_inspections(store, "NORTH", "2026-08-01", 30)
    by_code = {row["code"]: row for row in due["due"]}
    assert by_code["OF2"]["due_state"] == "never_inspected"
    # OF1 inspected 2026-03-01 on a 180-day interval: due 2026-08-28.
    assert by_code["OF1"]["next_inspection_due_on"] == "2026-08-28"
    assert by_code["OF1"]["due_state"] == "due_soon"
    watch = outfall_reports.outfall_watchlist(store, "2026-09-15")
    entries = {row["outfall_code"]: row for row in watch["outfalls"]}
    assert "inspection_overdue" in entries["OF1"]["reasons"]
    assert "port_availability_near_consent_floor" in entries["OF1"]["reasons"]
    assert "dilution_near_consent_floor" in entries["OF1"]["reasons"]
    assert entries["OF2"]["reasons"] == ["never_inspected", "no_plume_observation"]
    outfall.set_outfall_status(store, ACTOR, "OF2", "decommissioned")
    after = outfall_reports.outfall_watchlist(store, "2026-09-15")
    assert [row["outfall_code"] for row in after["outfalls"]] == ["OF1"]
