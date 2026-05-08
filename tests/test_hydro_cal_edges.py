"""Edge and refusal paths for hydraulic calibration modules."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import hydro_cal, network
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]
GOOD = ((10.0, 11.0), (30.0, 29.0), (50.0, 52.0), (30.0, 28.0), (12.0, 13.0))
BAD = ((10.0, 20.0), (30.0, 60.0), (50.0, 100.0), (30.0, 60.0), (12.0, 24.0))


def seed_catchment(store: Store, code: str = "NE", population: int = 10000) -> Row:
    return network.create_catchment(store, ACTOR, code, "NORTH", code, 100.0, population)


def seed_model(
    store: Store,
    code: str = "M1",
    version: str = "v1",
    catchment: str = "NE",
    infiltration: float = 2.0,
) -> Row:
    return hydro_cal.create_model(
        store,
        ACTOR,
        code,
        catchment,
        "Model",
        version,
        "SWMM",
        "assumed",
        0.013,
        infiltration,
        0.65,
        "2026-01-15",
        model_recal_interval_days=365,
    )


def seed_event(
    store: Store,
    code: str = "CAL1",
    model: str = "M1",
    kind: str = "calibration",
    series: tuple[tuple[float, float], ...] = GOOD,
    started: str = "2026-02-01",
    accept: bool = True,
) -> Row:
    event = hydro_cal.create_event(
        store, ACTOR, code, model, kind, "MON1", "flow", started, started
    )
    for index, (observed, modelled) in enumerate(series):
        hydro_cal.add_point(store, ACTOR, code, f"{started}T{index:02d}:00:00Z", observed, modelled)
    if accept:
        event = hydro_cal.accept_event(store, ACTOR, code)
    return event


@pytest.fixture()
def catchment(store: Store, plant: Row) -> Row:
    return seed_catchment(store)


def test_model_creation_refusals_and_retire_from_draft(store: Store, catchment: Row) -> None:
    seed_model(store)
    with pytest.raises(DomainError) as duplicate_code:
        seed_model(store, version="v2")
    assert duplicate_code.value.code == "duplicate"
    assert "M1" in str(duplicate_code.value)
    with pytest.raises(DomainError) as infiltration:
        seed_model(store, code="M2", version="v2", infiltration=100.1)
    assert infiltration.value.code == "invalid_input"
    assert "infiltration_mm_day" in str(infiltration.value)
    # The stated ceiling itself is accepted, not clamped or refused.
    at_ceiling = seed_model(store, code="M2", version="v2", infiltration=100.0)
    assert at_ceiling["infiltration_mm_day"] == 100.0
    seed_catchment(store, "SW", 4000)
    network.set_catchment_status(store, ACTOR, "SW", "decommissioned")
    with pytest.raises(DomainError) as decommissioned:
        seed_model(store, code="M3", catchment="SW")
    assert decommissioned.value.code == "conflict"
    assert "SW is decommissioned" in str(decommissioned.value)
    # Retiring straight from draft never touches an incumbent.
    retired = hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    assert retired["status"] == "retired"
    assert hydro_cal.active_model(store, "NE") is None


def test_event_creation_and_freeze_refusals(store: Store, catchment: Row) -> None:
    seed_model(store)
    with pytest.raises(DomainError) as backwards:
        hydro_cal.create_event(
            store, ACTOR, "EV1", "M1", "calibration", "MON1", "flow", "2026-02-02", "2026-02-01"
        )
    assert backwards.value.code == "invalid_input"
    assert "ended_on" in str(backwards.value)
    seed_event(store)
    with pytest.raises(DomainError) as duplicate_event:
        hydro_cal.create_event(
            store, ACTOR, "CAL1", "M1", "verification", "MON1", "flow", "2026-03-01", "2026-03-01"
        )
    assert duplicate_event.value.code == "duplicate"
    with pytest.raises(DomainError) as reaccept:
        hydro_cal.accept_event(store, ACTOR, "CAL1")
    assert reaccept.value.code == "conflict"
    assert "is accepted" in str(reaccept.value)
    voided = hydro_cal.void_event(store, ACTOR, "CAL1", "logger drift")
    assert voided["status"] == "voided"
    assert voided["void_reason"] == "logger drift"
    with pytest.raises(DomainError) as revoid:
        hydro_cal.void_event(store, ACTOR, "CAL1", "again")
    assert revoid.value.code == "conflict"
    assert "already voided" in str(revoid.value)
    seed_model(store, code="M2", version="v2")
    hydro_cal.set_model_status(store, ACTOR, "M2", "retired")
    with pytest.raises(DomainError) as retired_model:
        hydro_cal.create_event(
            store, ACTOR, "EV2", "M2", "calibration", "MON1", "flow", "2026-03-01", "2026-03-01"
        )
    assert retired_model.value.code == "conflict"
    assert "M2 is retired" in str(retired_model.value)
