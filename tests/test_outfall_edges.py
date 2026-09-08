"""Outfall edge paths: count guards, decommissioned parents, watchlist."""

from __future__ import annotations

import pytest

from settlepoint import outfall, outfall_campaigns, outfall_inspections, outfall_plume, outfall_tide
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_outfall import seed_inspection, seed_outfall


def test_inspection_count_guards(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    # Blocked plus damaged cannot exceed the ports actually inspected.
    with pytest.raises(DomainError) as exc:
        seed_inspection(store, ports_inspected=20, ports_blocked=15, inspection_ports_damaged=6)
    assert exc.value.code == "invalid_input"
    assert exc.value.message == (
        "ports_blocked: blocked plus damaged must not exceed ports inspected"
    )
    with pytest.raises(DomainError) as exc:
        seed_inspection(store, ports_blocked=4, inspection_max_blockage_pct=100.1)
    assert exc.value.message == "max_blockage_pct: must be at most 100"
    # A measured blockage with no blocked port is contradictory.
    with pytest.raises(DomainError) as exc:
        seed_inspection(store, ports_blocked=0, inspection_max_blockage_pct=10.0)
    assert exc.value.message == ("max_blockage_pct: no blocked ports but a blockage was measured")
    # The diffuser has 40 ports; inspecting 41 is refused, 40 is not.
    with pytest.raises(DomainError) as exc:
        seed_inspection(store, ports_inspected=41, ports_blocked=0)
    assert exc.value.code == "invalid_input"
    assert exc.value.message == "ports_inspected: outfall OF1 has only 40 diffuser ports"
    assert outfall_inspections.list_inspections(store, "OF1") == []


def test_decommissioned_outfall_refuses_children(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    outfall.set_outfall_status(store, ACTOR, "OF1", "decommissioned")
    with pytest.raises(DomainError) as exc:
        outfall_campaigns.create_campaign(
            store, ACTOR, "CAMP1", "OF1", "Clean", "cleaning", "marine", "2026-04-01", "2026-04-30"
        )
    assert exc.value.code == "conflict"
    assert exc.value.message == "outfall OF1 is decommissioned"
    with pytest.raises(DomainError) as exc:
        outfall_plume.create_observation(
            store, ACTOR, "PL1", "OF1", "2026-03-02", "ebb", "dye_tracer", 150.0
        )
    assert exc.value.code == "conflict"
    assert exc.value.message == "outfall OF1 is decommissioned"
    with pytest.raises(DomainError) as exc:
        outfall_tide.create_window(
            store,
            ACTOR,
            "TW1",
            "OF1",
            "2026-03-05T02:00:00Z",
            "2026-03-05T08:00:00Z",
            "ebb",
            6000.0,
        )
    assert exc.value.code == "conflict"
    assert exc.value.message == "outfall OF1 is decommissioned"


def test_tide_window_bounds_and_actual_volume(store: Store, plant: dict[str, object]) -> None:
    seed_outfall(store)
    # 49 hours exceeds the 48-hour cap; exactly 48 hours is allowed.
    with pytest.raises(DomainError) as exc:
        outfall_tide.create_window(
            store,
            ACTOR,
            "TW1",
            "OF1",
            "2026-03-05T02:00:00Z",
            "2026-03-07T03:00:00Z",
            "ebb",
            6000.0,
        )
    assert exc.value.message == "closes_at: a tide window must not exceed 48 hours"
    with pytest.raises(DomainError) as exc:
        outfall_tide.create_window(
            store,
            ACTOR,
            "TW1",
            "OF1",
            "2026-03-05T02:00:00Z",
            "2026-03-05T08:00:00Z",
            "ebb",
            6000.0,
            window_tide_height_m=20.1,
        )
    assert exc.value.message == "tide_height_m: must be between -15 and 20"
    window = outfall_tide.create_window(
        store,
        ACTOR,
        "TW1",
        "OF1",
        "2026-03-05T02:00:00Z",
        "2026-03-07T02:00:00Z",
        "ebb",
        9600.0,
        window_tide_height_m=20.0,
    )
    assert window["duration_hours"] == 48.0
    assert window["planned_rate_m3_h"] == 200.0
    # Only completion records an actual volume.
    with pytest.raises(DomainError) as exc:
        outfall_tide.set_window_status(store, ACTOR, "TW1", "active", window_actual_volume_m3=100.0)
    assert exc.value.code == "invalid_input"
    assert exc.value.message == (
        "actual_volume_m3: only a completed window records an actual volume"
    )
    assert outfall_tide.get_window(store, "TW1")["status"] == "planned"
