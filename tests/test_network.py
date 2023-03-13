"""Catchments: creation rules, listing, and status transitions."""

from __future__ import annotations

import pytest

from settlepoint import network, network_assets, network_events, network_overflows, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_create_and_get_catchment(store: Store, plant: dict[str, object]) -> None:
    created = network.create_catchment(
        store, ACTOR, "north-east", "NORTH", "North East", 125.5, 42000
    )
    assert created["code"] == "NORTH-EAST"
    assert created["plant_code"] == "NORTH"
    assert created["status"] == "active"
    assert created["manholes"] == 0
    assert created["pipe_segments"] == 0
    assert created["in_service_length_m"] == 0
    assert network.get_catchment(store, "NORTH-EAST")["area_ha"] == 125.5


def test_catchment_validation(store: Store, plant: dict[str, object]) -> None:
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "GHOST", "Nowhere", 10.0)
    assert excinfo.value.code == "not_found"
    with pytest.raises(DomainError):
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Zero area", 0.0)
    with pytest.raises(DomainError):
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Negative pop", 10.0, -1)
    network.create_catchment(store, ACTOR, "C1", "NORTH", "One", 10.0)
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Again", 10.0)
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError) as excinfo:
        network.get_catchment(store, "GHOST")
    assert excinfo.value.code == "not_found"


def test_catchment_on_decommissioned_plant_refused(store: Store, plant: dict[str, object]) -> None:
    plants.set_plant_status(store, ACTOR, "NORTH", "decommissioned")
    with pytest.raises(DomainError) as excinfo:
        network.create_catchment(store, ACTOR, "C1", "NORTH", "Late", 10.0)
    assert excinfo.value.code == "conflict"


def test_list_catchments_filters(store: Store, plant: dict[str, object]) -> None:
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 9000.0)
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)
    network.create_catchment(store, ACTOR, "NW", "NORTH", "North West", 80.0, 500)
    network.create_catchment(store, ACTOR, "SE", "SOUTH", "South East", 60.0, 250)
    network.set_catchment_status(store, ACTOR, "NW", "offline")
    assert [row["code"] for row in network.list_catchments(store)] == ["NE", "NW", "SE"]
    assert [row["code"] for row in network.list_catchments(store, "NORTH")] == ["NE", "NW"]
    assert [row["code"] for row in network.list_catchments(store, status="offline")] == ["NW"]
    with pytest.raises(DomainError):
        network.list_catchments(store, status="flooded")


def test_catchment_status_transitions(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0)
    assert network.set_catchment_status(store, ACTOR, "NE", "offline")["status"] == "offline"
    assert network.set_catchment_status(store, ACTOR, "NE", "active")["status"] == "active"
    network.set_catchment_status(store, ACTOR, "NE", "decommissioned")
    with pytest.raises(DomainError) as excinfo:
        network.set_catchment_status(store, ACTOR, "NE", "active")
    assert excinfo.value.code == "invalid_transition"


@pytest.fixture()
def catchment(store: Store, plant: dict[str, object]) -> dict[str, object]:
    return network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)


def test_create_and_get_manhole(store: Store, catchment: dict[str, object]) -> None:
    created = network_assets.create_manhole(
        store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2, location="High Street junction"
    )
    assert created["status"] == "operational"
    assert created["computed_depth_m"] == 3.2
    assert created["incoming_pipes"] == 0
    assert created["outgoing_pipes"] == 0
    assert network.get_catchment(store, "NE")["manholes"] == 1


def test_manhole_level_validation(store: Store, catchment: dict[str, object]) -> None:
    # Cover below invert.
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.0, 49.0, 52.0)
    assert excinfo.value.code == "invalid_input"
    # Recorded depth disagrees with the levels by more than tolerance.
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 1.0, 52.4, 49.2)
    assert "depth_m" in excinfo.value.message
    # Within tolerance is accepted.
    ok = network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.0, 52.4, 49.2)
    assert ok["depth_m"] == 3.0
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    assert excinfo.value.code == "duplicate"
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_manhole(store, ACTOR, "MH2", "GHOST", 3.2, 52.4, 49.2)
    assert excinfo.value.code == "not_found"


def test_manhole_list_and_status(store: Store, catchment: dict[str, object]) -> None:
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 2.8, 51.0, 48.2)
    network_assets.set_manhole_status(store, ACTOR, "MH2", "blocked")
    assert [row["code"] for row in network_assets.list_manholes(store, "NE")] == ["MH1", "MH2"]
    blocked = network_assets.list_manholes(store, status="blocked")
    assert [row["code"] for row in blocked] == ["MH2"]
    assert network_assets.set_manhole_status(store, ACTOR, "MH2", "operational")
    network_assets.set_manhole_status(store, ACTOR, "MH1", "sealed")
    with pytest.raises(DomainError) as excinfo:
        network_assets.set_manhole_status(store, ACTOR, "MH1", "blocked")
    assert excinfo.value.code == "invalid_transition"


@pytest.fixture()
def manholes(store: Store, catchment: dict[str, object]) -> None:
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
    network_assets.create_manhole(store, ACTOR, "MH3", "NE", 3.5, 51.7, 48.2)


def test_create_pipe_computes_gradient(store: Store, manholes: None) -> None:
    pipe = network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    assert pipe["catchment_code"] == "NE"
    assert pipe["fall_m"] == 0.8
    assert pipe["gradient_pct"] == 1.0
    assert pipe["flat"] is False
    assert pipe["latest_condition_grade"] is None
    catchment_row = network.get_catchment(store, "NE")
    assert catchment_row["pipe_segments"] == 1
    assert catchment_row["in_service_length_m"] == 80.0
    assert network_assets.get_manhole(store, "MH1")["outgoing_pipes"] == 1
    assert network_assets.get_manhole(store, "MH2")["incoming_pipes"] == 1


def test_flat_pipe_is_flagged_not_refused(store: Store, manholes: None) -> None:
    pipe = network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 225, 200.0, "pvc")
    assert pipe["gradient_pct"] == 0.1
    assert pipe["flat"] is True


def test_pipe_validation(store: Store, manholes: None) -> None:
    # Uphill: downstream invert above upstream.
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_pipe(store, ACTOR, "PX", "MH2", "MH1", 300, 80.0, "clay")
    assert excinfo.value.code == "conflict"
    with pytest.raises(DomainError):
        network_assets.create_pipe(store, ACTOR, "PX", "MH1", "MH1", 300, 80.0, "clay")
    with pytest.raises(DomainError):
        network_assets.create_pipe(store, ACTOR, "PX", "MH1", "MH2", 50, 80.0, "clay")
    with pytest.raises(DomainError):
        network_assets.create_pipe(store, ACTOR, "PX", "MH1", "MH2", 300, 80.0, "bamboo")
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_pipe(store, ACTOR, "P2", "MH1", "MH2", 300, 80.0, "pvc")
    assert excinfo.value.code == "conflict"


def test_pipe_cross_catchment_refused(store: Store, manholes: None) -> None:
    network.create_catchment(store, ACTOR, "NW", "NORTH", "North West", 50.0)
    network_assets.create_manhole(store, ACTOR, "MH9", "NW", 3.0, 50.0, 47.0)
    with pytest.raises(DomainError) as excinfo:
        network_assets.create_pipe(store, ACTOR, "PX", "MH1", "MH9", 300, 80.0, "clay")
    assert excinfo.value.code == "conflict"


def test_pipe_list_and_status(store: Store, manholes: None) -> None:
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 225, 60.0, "pvc")
    assert [row["code"] for row in network_assets.list_pipes(store, "NE")] == ["P1", "P2"]
    assert [row["code"] for row in network_assets.list_pipes(store, material="pvc")] == ["P2"]
    network_assets.set_pipe_status(store, ACTOR, "P1", "collapsed")
    collapsed = network_assets.list_pipes(store, status="collapsed")
    assert [row["code"] for row in collapsed] == ["P1"]
    with pytest.raises(DomainError) as excinfo:
        network_assets.set_pipe_status(store, ACTOR, "P1", "in_service")
    assert excinfo.value.code == "invalid_transition"
    assert network_assets.set_pipe_status(store, ACTOR, "P1", "out_of_service")


@pytest.fixture()
def pipes(store: Store, manholes: None) -> None:
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 225, 60.0, "pvc")


def test_inspection_due_date_by_grade(store: Store, pipes: None) -> None:
    poor = network_events.create_inspection(
        store, ACTOR, "I1", "P1", "2026-01-01", "cctv", 4, "sam", defects="Root ingress"
    )
    assert poor["next_due_on"] == "2026-07-02"
    sound = network_events.create_inspection(
        store, ACTOR, "I2", "P2", "2026-01-01", "cctv", 1, "sam"
    )
    assert sound["next_due_on"] == "2030-12-31"
    explicit = network_events.create_inspection(
        store,
        ACTOR,
        "I3",
        "P1",
        "2026-02-01",
        "sonar",
        3,
        "sam",
        next_due_on="2027-01-15",
    )
    assert explicit["next_due_on"] == "2027-01-15"
    assert network_assets.get_pipe(store, "P1")["latest_condition_grade"] == 3


def test_inspection_validation(store: Store, pipes: None) -> None:
    with pytest.raises(DomainError):
        network_events.create_inspection(store, ACTOR, "I1", "P1", "2026-01-01", "cctv", 6, "sam")
    with pytest.raises(DomainError):
        network_events.create_inspection(store, ACTOR, "I1", "P1", "2026-01-01", "xray", 3, "sam")
    with pytest.raises(DomainError) as excinfo:
        network_events.create_inspection(
            store,
            ACTOR,
            "I1",
            "P1",
            "2026-01-01",
            "cctv",
            3,
            "sam",
            next_due_on="2025-12-31",
        )
    assert excinfo.value.code == "invalid_input"
    with pytest.raises(DomainError) as excinfo:
        network_events.create_inspection(
            store, ACTOR, "I1", "GHOST", "2026-01-01", "cctv", 3, "sam"
        )
    assert excinfo.value.code == "not_found"


def test_inspections_due_and_condition_summary(store: Store, pipes: None) -> None:
    # Neither pipe inspected yet: both due.
    due = network_events.inspections_due(store, "2026-06-01")
    assert [row["pipe_code"] for row in due] == ["P1", "P2"]
    network_events.create_inspection(store, ACTOR, "I1", "P1", "2026-01-01", "cctv", 5, "sam")
    network_events.create_inspection(store, ACTOR, "I2", "P2", "2026-01-01", "cctv", 2, "sam")
    due = network_events.inspections_due(store, "2026-06-01")
    assert [row["pipe_code"] for row in due] == ["P1"]
    assert due[0]["condition_grade"] == 5
    summary = network_events.condition_summary(store, "NE")
    assert summary["poor_condition_pipes"] == 1
    assert summary["uninspected_pipes"] == 0
    assert {row["grade"]: row["pipes"] for row in summary["by_grade"]} == {2: 1, 5: 1}
    listed = network_events.list_inspections(store, min_grade=4)
    assert [row["code"] for row in listed] == ["I1"]


def test_overflow_lifecycle(store: Store, manholes: None) -> None:
    event = network_overflows.create_overflow(
        store,
        ACTOR,
        "CSO1",
        "NE",
        "2026-03-01T02:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=120.0,
        manhole_code="MH1",
        receiving_water="River North",
    )
    assert event["status"] == "open"
    assert event["duration_hours"] is None
    contained = network_overflows.transition_overflow(store, ACTOR, "CSO1", "contained")
    assert contained["status"] == "contained"
    with pytest.raises(DomainError) as excinfo:
        network_overflows.transition_overflow(store, ACTOR, "CSO1", "closed")
    assert excinfo.value.code == "invalid_input"
    closed = network_overflows.transition_overflow(
        store,
        ACTOR,
        "CSO1",
        "closed",
        ended_at="2026-03-01T05:30:00Z",
        estimated_volume_m3=145.5,
    )
    assert closed["status"] == "closed"
    assert closed["duration_hours"] == 3.5
    assert closed["estimated_volume_m3"] == 145.5
    with pytest.raises(DomainError) as excinfo:
        network_overflows.transition_overflow(store, ACTOR, "CSO1", "open")
    assert excinfo.value.code == "invalid_transition"


def test_overflow_validation(store: Store, manholes: None) -> None:
    network.create_catchment(store, ACTOR, "NW", "NORTH", "North West", 50.0)
    network_assets.create_manhole(store, ACTOR, "MH9", "NW", 3.0, 50.0, 47.0)
    with pytest.raises(DomainError) as excinfo:
        network_overflows.create_overflow(
            store,
            ACTOR,
            "CSO1",
            "NE",
            "2026-03-01T02:00:00Z",
            "blockage",
            manhole_code="MH9",
        )
    assert excinfo.value.code == "conflict"
    with pytest.raises(DomainError):
        network_overflows.create_overflow(
            store,
            ACTOR,
            "CSO1",
            "NE",
            "2026-03-01T02:00:00Z",
            "blockage",
            ended_at="2026-03-01T01:00:00Z",
        )
    with pytest.raises(DomainError):
        network_overflows.create_overflow(
            store, ACTOR, "CSO1", "NE", "2026-03-01T02:00:00Z", "act_of_god"
        )
    historical = network_overflows.create_overflow(
        store,
        ACTOR,
        "CSO2",
        "NE",
        "2026-02-01T00:00:00Z",
        "pump_failure",
        estimated_volume_m3=40.0,
        ended_at="2026-02-01T02:00:00Z",
    )
    assert historical["status"] == "closed"
    assert historical["duration_hours"] == 2.0


def test_overflow_list_and_summary(store: Store, catchment: dict[str, object]) -> None:
    network_overflows.create_overflow(
        store,
        ACTOR,
        "CSO1",
        "NE",
        "2026-03-01T02:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=100.0,
        ended_at="2026-03-01T06:00:00Z",
    )
    network_overflows.create_overflow(
        store,
        ACTOR,
        "CSO2",
        "NE",
        "2026-03-15T02:00:00Z",
        "heavy_rainfall",
        estimated_volume_m3=50.0,
    )
    network_overflows.create_overflow(
        store,
        ACTOR,
        "CSO3",
        "NE",
        "2026-04-01T02:00:00Z",
        "blockage",
        estimated_volume_m3=10.0,
        ended_at="2026-04-01T03:00:00Z",
    )
    march = network_overflows.list_overflows(
        store, "NE", since="2026-03-01T00:00:00Z", until="2026-03-31T23:59:59Z"
    )
    assert [row["code"] for row in march] == ["CSO2", "CSO1"]
    summary = network_overflows.overflow_summary(store, "NE")
    assert summary["events"] == 3
    assert summary["total_volume_m3"] == 160.0
    assert summary["open_events"] == 1
    assert summary["mean_duration_hours"] == 2.5
    by_cause = {row["cause"]: row["events"] for row in summary["by_cause"]}
    assert by_cause == {"blockage": 1, "heavy_rainfall": 2}
