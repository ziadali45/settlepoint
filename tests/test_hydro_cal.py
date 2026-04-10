"""Model register, events, points, adjustments and recalibration."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import hydro_cal, network
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]
# A clean hydrograph shape the model tracks closely.
GOOD_SERIES = ((10.0, 11.0), (30.0, 29.0), (50.0, 52.0), (30.0, 28.0), (12.0, 13.0))


def seed_model(store: Store, code: str = "M1", version: str = "v1", catchment: str = "NE") -> Row:
    return hydro_cal.create_model(
        store,
        ACTOR,
        code,
        catchment,
        "North East model",
        version,
        "InfoWorks ICM",
        "material_table",
        0.013,
        2.0,
        0.65,
        "2026-01-15",
        model_recal_interval_days=365,
    )


def seed_event(
    store: Store,
    code: str = "CAL1",
    model: str = "M1",
    kind: str = "calibration",
    series: tuple[tuple[float, float], ...] = GOOD_SERIES,
    monitor: str = "MON1",
    started: str = "2026-02-01",
    accept: bool = True,
) -> Row:
    event = hydro_cal.create_event(
        store,
        ACTOR,
        code,
        model,
        kind,
        monitor,
        "flow_depth",
        started,
        started,
        event_rainfall_mm=18.5,
        event_antecedent_dry_days=3,
    )
    for index, (observed, modelled) in enumerate(series):
        hydro_cal.add_point(
            store,
            ACTOR,
            code,
            f"{started}T{index:02d}:00:00Z",
            observed,
            modelled,
            point_observed_depth_m=observed / 50.0,
            point_modelled_depth_m=modelled / 50.0,
        )
    if accept:
        event = hydro_cal.accept_event(store, ACTOR, code)
    return event


@pytest.fixture()
def catchment(store: Store, plant: Row) -> Row:
    return network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)


def test_model_register_and_single_active(store: Store, catchment: Row) -> None:
    first = seed_model(store)
    assert first["status"] == "draft"
    assert first["plant_code"] == "NORTH"
    assert first["events"] == 0
    seed_model(store, code="M2", version="v2")
    hydro_cal.set_model_status(store, ACTOR, "M1", "active")
    hydro_cal.set_model_status(store, ACTOR, "M2", "active")
    # Activating v2 superseded v1 in the same step.
    assert hydro_cal.get_model(store, "M1")["status"] == "superseded"
    active = hydro_cal.active_model(store, "NE")
    assert active is not None and active["code"] == "M2"
    assert [m["code"] for m in hydro_cal.list_models(store, plant_code="NORTH")] == ["M1", "M2"]
    with pytest.raises(DomainError) as dup_version:
        seed_model(store, code="M3", version="v2")
    assert dup_version.value.code == "duplicate"
    with pytest.raises(DomainError) as bad_roughness:
        hydro_cal.create_model(
            store, ACTOR, "M4", "NE", "Bad", "v4", "SWMM", "assumed", 0.5, 1.0, 0.5, "2026-01-01"
        )
    assert bad_roughness.value.code == "invalid_input"
    with pytest.raises(DomainError) as retired_jump:
        hydro_cal.set_model_status(store, ACTOR, "M2", "draft")
    assert retired_jump.value.code == "invalid_transition"


def test_event_points_freeze_on_accept(store: Store, catchment: Row) -> None:
    seed_model(store)
    event = seed_event(store, accept=False)
    assert event["points"] == 0  # counts refresh on re-read
    shown = hydro_cal.get_event(store, "CAL1")
    assert shown["points"] == 5
    assert shown["good_points"] == 5
    assert shown["depth_points"] == 5
    assert shown["duration_days"] == 1
    hydro_cal.accept_event(store, ACTOR, "CAL1")
    with pytest.raises(DomainError) as frozen:
        hydro_cal.add_point(store, ACTOR, "CAL1", "2026-02-01T09:00:00Z", 10.0, 10.0)
    assert frozen.value.code == "conflict"
    points = hydro_cal.list_points(store, "CAL1")
    assert points[0]["flow_error_l_s"] == 1.0
    assert points[0]["depth_error_m"] == 0.02


def test_event_refusals(store: Store, catchment: Row) -> None:
    seed_model(store)
    seed_event(store, code="CAL1", accept=False)
    with pytest.raises(DomainError) as outside:
        hydro_cal.add_point(store, ACTOR, "CAL1", "2026-02-03T00:00:00Z", 10.0, 10.0)
    assert outside.value.code == "invalid_input"
    with pytest.raises(DomainError) as half_depth:
        hydro_cal.add_point(
            store, ACTOR, "CAL1", "2026-02-01T08:00:00Z", 10.0, 10.0, point_observed_depth_m=0.5
        )
    assert half_depth.value.code == "invalid_input"
    with pytest.raises(DomainError) as dup_point:
        hydro_cal.add_point(store, ACTOR, "CAL1", "2026-02-01T00:00:00Z", 10.0, 10.0)
    assert dup_point.value.code == "duplicate"
    hydro_cal.create_event(
        store, ACTOR, "THIN", "M1", "verification", "MON1", "flow", "2026-03-01", "2026-03-01"
    )
    hydro_cal.add_point(store, ACTOR, "THIN", "2026-03-01T00:00:00Z", 10.0, 10.0)
    with pytest.raises(DomainError) as thin:
        hydro_cal.accept_event(store, ACTOR, "THIN")
    assert thin.value.code == "conflict"
    voided = hydro_cal.void_event(store, ACTOR, "THIN", "logger failed")
    assert voided["status"] == "voided"
    assert [e["code"] for e in hydro_cal.list_events(store, kind="calibration")] == ["CAL1"]
