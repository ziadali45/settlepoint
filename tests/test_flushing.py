"""Flushing routes, sediment risk, scheduling and effectiveness."""

from __future__ import annotations

import pytest

from settlepoint import flushing, flushing_programme, network, network_assets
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
