"""Flushing routes, sediment risk, scheduling and effectiveness."""

from __future__ import annotations

import pytest

from settlepoint import (
    flushing,
    flushing_programme,
    flushing_reports,
    network,
    network_assets,
    network_overflows,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def seed_network(store: Store) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 50.0, 4000)
    for code, catchment, depth, cover, invert in (
        ("MH1", "NE", 3.2, 52.4, 49.2),
        ("MH2", "NE", 3.4, 51.8, 48.4),
        ("MH3", "NE", 3.45, 51.8, 48.35),
        ("MH4", "SW", 3.0, 50.0, 47.0),
        ("MH5", "SW", 3.0, 49.5, 46.5),
    ):
        network_assets.create_manhole(store, ACTOR, code, catchment, depth, cover, invert)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 100.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 200, 50.0, "pvc")
    network_assets.create_pipe(store, ACTOR, "P3", "MH4", "MH5", 300, 80.0, "clay")


@pytest.fixture()
def routed(store: Store, plant: dict[str, object]) -> Store:
    seed_network(store)
    flushing.create_route(store, ACTOR, "R1", "NE", "High Street", 90, 0.9, 2, criticality="high")
    flushing.add_segment(store, ACTOR, "S1", "R1", "P1", 1)
    flushing.add_segment(store, ACTOR, "S2", "R1", "P2", 2)
    return store


def expect(code: str, fn: object) -> None:
    with pytest.raises(DomainError) as exc:
        fn()  # type: ignore[operator]
    assert exc.value.code == code


def test_route_and_segment_values(routed: Store) -> None:
    route = flushing.get_route(routed, "R1")
    assert (route["segments"], route["total_length_m"], route["min_diameter_mm"]) == (2, 150.0, 200)
    assert [r["code"] for r in flushing.list_routes(routed, "NE", "active")] == ["R1"]
    assert flushing.list_routes(routed, status="retired") == []
    segments = flushing.route_segments(routed, "R1")
    assert [(s["pipe_code"], s["gradient_pct"], s["flat"]) for s in segments] == [
        ("P1", 0.8, False),
        ("P2", 0.1, True),
    ]
    assert segments[0]["volume_m3"] == pytest.approx(7.069, abs=0.001)
    assert flushing.route_volume_m3(segments) == pytest.approx(8.64, abs=0.001)
    assert flushing.pipe_volume_m3(1000, 10.0) == pytest.approx(7.854, abs=0.001)
    grouped = flushing.segments_by_route(routed, "NE")
    assert [s["code"] for s in grouped["R1"]] == ["S1", "S2"]
    suspended = flushing.set_route_status(routed, ACTOR, "R1", "suspended")
    assert suspended["status"] == "suspended"
    expect(
        "invalid_transition", lambda: flushing.set_route_status(routed, ACTOR, "R1", "suspended")
    )
    assert flushing.set_route_status(routed, ACTOR, "R1", "active")["status"] == "active"
    expect("not_found", lambda: flushing.get_route(routed, "NOPE"))


def test_route_and_segment_refusals(routed: Store) -> None:
    create = flushing.create_route
    expect("duplicate", lambda: create(routed, ACTOR, "R1", "NE", "X", 30, 1.0, 2))
    expect("invalid_input", lambda: create(routed, ACTOR, "R9", "NE", "X", 0, 1.0, 2))
    expect("invalid_input", lambda: create(routed, ACTOR, "R9", "NE", "X", 30, 9.0, 2))
    expect("invalid_input", lambda: create(routed, ACTOR, "R9", "NE", "X", 30, 1.0, 0))
    expect(
        "invalid_input",
        lambda: create(routed, ACTOR, "R9", "NE", "X", 30, 1.0, 2, criticality="urgent"),
    )
    expect("not_found", lambda: create(routed, ACTOR, "R9", "ZZ", "X", 30, 1.0, 2))
    network.create_catchment(routed, ACTOR, "OLD", "NORTH", "Old", 10.0)
    network.set_catchment_status(routed, ACTOR, "OLD", "decommissioned")
    expect("conflict", lambda: flushing.create_route(routed, ACTOR, "R9", "OLD", "X", 30, 1.0, 2))
    expect("duplicate", lambda: flushing.add_segment(routed, ACTOR, "S1", "R1", "P2", 9))
    expect("conflict", lambda: flushing.add_segment(routed, ACTOR, "S9", "R1", "P1", 9))
    expect("conflict", lambda: flushing.add_segment(routed, ACTOR, "S9", "R1", "P2", 1))
    expect("conflict", lambda: flushing.add_segment(routed, ACTOR, "S9", "R1", "P3", 9))
    network_assets.set_pipe_status(routed, ACTOR, "P3", "out_of_service")
    flushing.create_route(routed, ACTOR, "R2", "SW", "South", 60, 0.8, 2)
    expect("invalid_input", lambda: flushing.add_segment(routed, ACTOR, "S9", "R2", "P3", 1))
    flushing.set_route_status(routed, ACTOR, "R2", "retired")
    expect("conflict", lambda: flushing.add_segment(routed, ACTOR, "S9", "R2", "P3", 1))
    expect("invalid_input", lambda: flushing.add_segment(routed, ACTOR, "S9", "R1", "P1", 0))


def test_sediment_verdicts_and_refusals(routed: Store) -> None:
    heavy = flushing.record_sediment(routed, ACTOR, "O1", "P1", "2026-02-01", 90.0, 4, "cctv")
    assert heavy["depth_pct_of_diameter"] == 30.0
    assert heavy["band"] == "heavy"
    assert heavy["problems"] == ["heavy_sediment", "high_sediment_grade"]
    assert heavy["acceptable"] is False
    clean = flushing.record_sediment(routed, ACTOR, "O2", "P1", "2026-02-02", 9.0, 1, "manual")
    assert (clean["band"], clean["acceptable"]) == ("clean", True)
    record = flushing.record_sediment
    for depth, band in ((30.0, "light"), (60.0, "moderate"), (180.0, "severe")):
        row = record(routed, ACTOR, f"OX{int(depth)}", "P1", "2026-02-03", depth, 2, "sonar")
        assert row["band"] == band
    listed = flushing.list_sediment(routed, "P1", "2026-02-02", "2026-02-02")
    assert [o["code"] for o in listed] == ["O2"]
    assert len(flushing.list_sediment(routed)) == 5
    for code, depth, grade, method, error in (
        ("O9", 301.0, 3, "cctv", "invalid_input"),
        ("O9", 10.0, 6, "cctv", "invalid_input"),
        ("O9", 10.0, 3, "guess", "invalid_input"),
        ("O1", 10.0, 3, "cctv", "duplicate"),
    ):
        expect(
            error,
            lambda c=code, d=depth, g=grade, m=method: record(
                routed, ACTOR, c, "P1", "2026-02-01", d, g, m
            ),
        )


def seed_sediment(store: Store) -> None:
    flushing.record_sediment(store, ACTOR, "O1", "P1", "2026-02-01", 90.0, 4, "cctv")
    flushing.record_sediment(store, ACTOR, "O2", "P2", "2026-02-01", 50.0, 5, "sonar")


def test_route_risk_exact(routed: Store) -> None:
    unknown = flushing_programme.route_risk(routed, "R1", "2026-03-01")
    assert unknown["risk_score"] is None and unknown["band"] == "unknown"
    assert unknown["partial"] is True and unknown["observed_segments"] == 0
    seed_sediment(routed)
    risk = flushing_programme.route_risk(routed, "R1", "2026-03-01")
    assert [s["risk_score"] for s in risk["segments"]] == [54.75, 70.0]
    assert risk["weighted_risk_score"] == 59.83
    assert risk["risk_score"] == 63.9
    assert risk["priority_score"] == 79.88
    assert (risk["band"], risk["worst_pipe_code"], risk["partial"]) == ("high", "P2", False)
    assert flushing_programme.segment_risk_score({"flat": False, "diameter_mm": 300}, None) is None
    for score, band in ((10.0, "low"), (30.0, "moderate"), (60.0, "high"), (80.0, "severe")):
        assert flushing_programme.risk_band(score) == band
    assert flushing_programme.effective_interval_days(90, 70.0) == 45
    assert flushing_programme.effective_interval_days(90, 40.0) == 68
    assert flushing_programme.effective_interval_days(90, None) == 90


def seed_event(store: Store) -> dict[str, object]:
    return flushing_reports.record_event(
        store, ACTOR, "E1", "R1", "2026-03-01", 25.0, 60.0, 1.0, 120.0, 80.0, 20.0, 4.0, 6000
    )


def test_schedule_due_and_budget(routed: Store) -> None:
    seed_sediment(routed)
    schedule = flushing_programme.flushing_schedule(routed, "NE", "2026-03-01")
    entry = schedule["routes"][0]
    assert entry["state"] == "never_flushed"
    assert entry["effective_interval_days"] == 68
    assert entry["estimated_water_m3"] == 25.92
    assert entry["estimated_crew_hours"] == 2.6
    assert schedule["overdue"] == ["R1"] and schedule["partial"] is False
    due = flushing_programme.flushing_due(routed, "NE", 30, "2026-03-01")
    assert due["overdue"] == 1 and [d["route_code"] for d in due["due"]] == ["R1"]
    budget = flushing_programme.flushing_budget(routed, 30, 100, 5000, "NE", "2026-03-01")
    assert budget["estimated_water_m3"] == 25.92
    assert (budget["water_cost_cents"], budget["crew_cost_cents"]) == (2592, 13000)
    assert budget["total_cost_cents"] == 15592 and budget["route_codes"] == ["R1"]
    seed_event(routed)
    soon = flushing_programme.flushing_schedule(routed, None, "2026-05-01")["routes"][0]
    assert (soon["next_due_on"], soon["state"], soon["days_until_due"]) == (
        "2026-05-08",
        "due_soon",
        7,
    )
    late = flushing_programme.flushing_schedule(routed, None, "2026-05-20")["routes"][0]
    assert (late["state"], late["days_overdue"]) == ("overdue", 12)
    empty = flushing_programme.flushing_schedule(routed, "SW", "2026-03-01")
    assert empty["routes"] == [] and empty["partial"] is True
    expect("invalid_input", lambda: flushing_programme.flushing_budget(routed, 0, 100, 5000))
    expect("invalid_input", lambda: flushing_programme.flushing_budget(routed, 30, -1, 5000))
    expect("invalid_input", lambda: flushing_programme.flushing_due(routed, None, -1))


def test_flush_event_verdicts_and_refusals(routed: Store) -> None:
    event = seed_event(routed)
    assert event["sediment_removal_pct"] == 75.0
    assert event["water_litres_per_metre"] == 166.67
    assert event["cost_per_kg_removed_cents"] == 50.0
    assert event["effective"] is True and event["meets_velocity_target"] is True
    poor = flushing_reports.record_event(
        routed, ACTOR, "E2", "R1", "2026-04-01", 10.0, 30.0, 0.5, 0.0, 50.0, 60.0, 2.0, 1000
    )
    assert poor["problems"] == ["velocity_below_target", "sediment_increased"]
    assert poor["cost_per_kg_removed_cents"] is None
    low = flushing_reports.record_event(
        routed, ACTOR, "E3", "R1", "2026-05-01", 10.0, 30.0, 1.0, 5.0, 50.0, 45.0, 2.0, 500
    )
    assert low["problems"] == ["low_sediment_removal"]
    assert [e["code"] for e in flushing_reports.list_events(routed, "R1")] == ["E1", "E2", "E3"]
    assert len(flushing_reports.list_events(routed, None, "NE", "2026-04-01", "2026-04-30")) == 1
    record = flushing_reports.record_event
    flushing.create_route(routed, ACTOR, "R2", "SW", "South", 60, 0.8, 2)
    for code, route, water, velocity, error in (
        ("E1", "R1", 10.0, 1.0, "duplicate"),
        ("E9", "R1", 0.0, 1.0, "invalid_input"),
        ("E9", "R1", 10.0, 9.0, "invalid_input"),
        ("E9", "R2", 10.0, 1.0, "conflict"),
    ):
        expect(
            error,
            lambda c=code, r=route, w=water, v=velocity: record(
                routed, ACTOR, c, r, "2026-06-01", w, 30.0, v, 5.0, 50.0, 10.0, 2.0, 500
            ),
        )
    flushing.set_route_status(routed, ACTOR, "R1", "suspended")
    expect(
        "conflict",
        lambda: record(
            routed, ACTOR, "E9", "R1", "2026-06-01", 10.0, 30.0, 1.0, 5.0, 50.0, 10.0, 2.0, 500
        ),
    )


def test_effectiveness_summary_trend_compare(routed: Store) -> None:
    seed_sediment(routed)
    seed_event(routed)
    for code, started in (
        ("B1", "2026-02-01T08:00:00Z"),
        ("B2", "2026-02-10T08:00:00Z"),
        ("B3", "2026-03-15T08:00:00Z"),
        ("B4", "2026-03-20T08:00:00Z"),
    ):
        cause = "blockage" if code != "B4" else "heavy_rainfall"
        network_overflows.create_overflow(routed, ACTOR, code, "NE", started, cause, 5.0)
    effect = flushing_reports.flushing_effectiveness(routed, "R1", "2026-03-01", "2026-03-31")
    assert effect["events"] == 1 and effect["mean_sediment_removal_pct"] == 75.0
    assert (effect["blockages_prior"], effect["blockages_current"]) == (2, 1)
    assert effect["blockage_reduction_pct"] == 50.0
    assert (effect["prior_since"], effect["prior_until"]) == ("2026-01-29", "2026-02-28")
    assert effect["cost_per_kg_removed_cents"] == 50.0
    assert effect["velocity_target_met_pct"] == 100.0 and effect["partial"] is False
    none = flushing_reports.flushing_effectiveness(routed, "R1", "2027-01-01", "2027-01-31")
    assert none["partial"] is True and none["mean_sediment_removal_pct"] is None
    summary = flushing_reports.flushing_summary(routed, "NE", None, None, "2026-03-02")
    assert (summary["routes"], summary["segments"], summary["events"]) == (1, 2, 1)
    assert summary["mean_risk_score"] == 63.9 and summary["overdue_routes"] == []
    assert summary["cost_cents"] == 6000 and summary["partial"] is False
    trend = flushing_reports.flushing_trend(routed, "NE")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["months"][0]["sediment_removed_kg"] == 120.0
    assert flushing_reports.flushing_trend(routed, "SW")["partial"] is True
    compare = flushing_reports.flushing_compare(routed, "2026-03-01", "2026-03-31")
    assert compare["best_catchment"] == "NE"
    assert compare["catchments"][0]["blockage_reduction_pct"] == 50.0
    assert compare["partial"] is True
    expect(
        "invalid_input",
        lambda: flushing_reports.flushing_compare(routed, "2026-03-31", "2026-03-01"),
    )
