"""Outfall register, consent floors and diffuser inspections."""

from __future__ import annotations

from typing import Any

import pytest

from settlepoint import outfall
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

Row = dict[str, Any]


def seed_outfall(store: Store, code: str = "OF1", plant_code: str = "NORTH") -> Row:
    return outfall.create_outfall(
        store,
        ACTOR,
        code,
        plant_code,
        "North Sea outfall",
        "North Sea",
        "sea",
        "EPR/2026/001",
        40,
        150.0,
        18.0,
        100.0,
        outfall_offshore_length_m=1200.0,
        outfall_min_port_availability_pct=80.0,
        outfall_inspection_interval_days=180,
    )


def seed_inspection(
    store: Store,
    code: str = "INSP1",
    inspected_on: str = "2026-03-01",
    ports_inspected: int = 40,
    ports_blocked: int = 4,
    **extra: Any,
) -> Row:
    return outfall.create_inspection(
        store,
        ACTOR,
        code,
        "OF1",
        inspected_on,
        "rov",
        "Dive Co",
        ports_inspected,
        ports_blocked,
        **extra,
    )


def test_outfall_register_and_consent(store: Store, plant: dict[str, object]) -> None:
    created = seed_outfall(store)
    assert created["status"] == "active"
    assert created["diffuser_ports"] == 40
    assert created["min_dilution_factor"] == 100.0
    assert created["inspections"] == 0
    assert created["latest_inspection_code"] is None
    assert [row["code"] for row in outfall.list_outfalls(store, "NORTH", "active")] == ["OF1"]
    with pytest.raises(DomainError) as exc:
        seed_outfall(store)
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store, None, "OF2", "NORTH", "X", "Sea", "sea", "C1", 10, 100.0, 5.0, 50.0
        )
    assert exc.value.code == "actor_required"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store, ACTOR, "OF2", "NORTH", "X", "Sea", "ocean", "C1", 0, 100.0, 5.0, 50.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        outfall.create_outfall(
            store,
            ACTOR,
            "OF2",
            "NORTH",
            "X",
            "Sea",
            "sea",
            "C1",
            10,
            100.0,
            5.0,
            50.0,
            outfall_min_port_availability_pct=101.0,
        )
    assert exc.value.code == "invalid_input"
    restated = outfall.set_outfall_consent(store, ACTOR, "OF1", "EPR/2026/002", 120.0, 85.0)
    assert restated["consent_ref"] == "EPR/2026/002"
    assert restated["min_dilution_factor"] == 120.0
    assert restated["min_port_availability_pct"] == 85.0
    assert outfall.set_outfall_status(store, ACTOR, "OF1", "standby")["status"] == "standby"
    assert outfall.set_outfall_status(store, ACTOR, "OF1", "active")["status"] == "active"
    outfall.set_outfall_status(store, ACTOR, "OF1", "decommissioned")
    with pytest.raises(DomainError) as exc:
        outfall.set_outfall_consent(store, ACTOR, "OF1", "EPR/3", 100.0, 80.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        seed_inspection(store)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        outfall.set_outfall_status(store, ACTOR, "OF1", "active")
    assert exc.value.code == "invalid_transition"


def test_inspection_availability_coverage_and_problems(
    store: Store, plant: dict[str, object]
) -> None:
    seed_outfall(store)
    full = seed_inspection(store, ports_blocked=4, inspection_ports_damaged=2)
    assert full["available_ports"] == 34
    assert full["port_availability_pct"] == 85.0
    assert full["coverage_pct"] == 100.0
    assert full["availability_margin_points"] == 5.0
    assert full["partial"] is False
    assert full["problems"] == ["damaged_ports"]
    assert full["compliant"] is False
    assert full["plant_code"] == "NORTH"
    partial = seed_inspection(
        store,
        code="INSP2",
        inspected_on="2026-04-01",
        ports_inspected=20,
        ports_blocked=6,
        inspection_max_blockage_pct=75.0,
        inspection_finding="mussel growth",
    )
    assert partial["port_availability_pct"] == 70.0
    assert partial["coverage_pct"] == 50.0
    assert partial["partial"] is True
    assert partial["problems"] == ["port_availability_below_consent", "severe_single_port_blockage"]
    shown = outfall.get_outfall(store, "OF1")
    assert shown["inspections"] == 2
    assert shown["latest_inspection_code"] == "INSP2"
    assert shown["latest_inspected_on"] == "2026-04-01"
    listed = outfall.list_inspections(store, "OF1", None, "2026-03-15", None)
    assert [row["code"] for row in listed] == ["INSP2"]
    assert outfall.get_inspection(store, "INSP1")["port_availability_pct"] == 85.0


def test_plume_dilution_verdicts(store: Store, plant: dict[str, object]) -> None:
    from settlepoint import outfall_plume

    seed_outfall(store)
    good = outfall_plume.create_observation(
        store,
        ACTOR,
        "PL1",
        "OF1",
        "2026-03-02",
        "ebb",
        "dye_tracer",
        150.0,
        plume_effluent_flow_m3d=20000.0,
        plume_current_speed_m_s=0.8,
        plume_mixing_zone_distance_m=100.0,
    )
    assert good["compliant"] is True
    assert good["dilution_ratio_to_consent"] == 1.5
    assert good["dilution_margin"] == 50.0
    assert good["watch"] is False
    assert good["slack_water"] is False
    watch = outfall_plume.create_observation(
        store, ACTOR, "PL2", "OF1", "2026-03-03", "slack", "drogue", 110.0
    )
    assert watch["compliant"] is True
    assert watch["watch"] is True
    assert watch["slack_water"] is True
    breach = outfall_plume.create_observation(
        store, ACTOR, "PL3", "OF1", "2026-03-04", "low_water", "adcp", 80.0
    )
    assert breach["compliant"] is False
    assert breach["problems"] == ["dilution_below_consent"]
    assert breach["dilution_ratio_to_consent"] == 0.8
    slack = outfall_plume.list_observations(store, "OF1", None, "slack")
    assert [row["code"] for row in slack] == ["PL2"]
    assert outfall_plume.get_observation(store, "PL1")["plant_code"] == "NORTH"
    shown = outfall.get_outfall(store, "OF1")
    assert shown["plume_observations"] == 3
    assert shown["latest_measured_dilution"] == 80.0
    with pytest.raises(DomainError) as exc:
        outfall_plume.create_observation(
            store, ACTOR, "PL4", "OF1", "2026-03-05", "ebb", "dye_tracer", 0.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        outfall_plume.create_observation(
            store, ACTOR, "PL4", "OF1", "2026-03-05", "spring", "dye_tracer", 120.0
        )
    assert exc.value.code == "invalid_input"


def test_campaign_tasks_gate_completion(store: Store, plant: dict[str, object]) -> None:
    from settlepoint import outfall_campaigns

    seed_outfall(store)
    campaign = outfall_campaigns.create_campaign(
        store,
        ACTOR,
        "CAMP1",
        "OF1",
        "Spring diffuser clean",
        "cleaning",
        "marine-team",
        "2026-04-01",
        "2026-04-30",
    )
    assert campaign["status"] == "planned"
    assert campaign["tasks"] == 0
    assert campaign["task_completion_pct"] is None
    outfall_campaigns.create_task(
        store, ACTOR, "TASK1", "CAMP1", "Jet ports 1-20", "dive-co", "2026-04-10"
    )
    outfall_campaigns.create_task(
        store, ACTOR, "TASK2", "CAMP1", "Jet ports 21-40", "dive-co", "2026-04-20"
    )
    with pytest.raises(DomainError) as exc:
        outfall_campaigns.create_task(
            store, ACTOR, "TASK3", "CAMP1", "Late work", "dive-co", "2026-05-01"
        )
    assert exc.value.code == "invalid_input"
    outfall_campaigns.set_campaign_status(store, ACTOR, "CAMP1", "active")
    with pytest.raises(DomainError) as exc:
        outfall_campaigns.set_campaign_status(store, ACTOR, "CAMP1", "complete")
    assert exc.value.code == "conflict"
    done = outfall_campaigns.set_task_status(
        store, ACTOR, "TASK1", "complete", task_completed_on="2026-04-09"
    )
    assert done["completed_on"] == "2026-04-09"
    assert done["outfall_code"] == "OF1"
    outfall_campaigns.set_task_status(store, ACTOR, "TASK2", "cancelled")
    finished = outfall_campaigns.set_campaign_status(store, ACTOR, "CAMP1", "complete")
    assert finished["status"] == "complete"
    assert finished["tasks"] == 2
    assert finished["open_tasks"] == 0
    assert finished["task_completion_pct"] == 50.0
    assert [row["code"] for row in outfall_campaigns.list_campaigns(store, "OF1")] == ["CAMP1"]
    assert [row["code"] for row in outfall_campaigns.list_tasks(store, "CAMP1", "complete")] == [
        "TASK1"
    ]
    with pytest.raises(DomainError) as exc:
        outfall_campaigns.create_task(
            store, ACTOR, "TASK4", "CAMP1", "More work", "dive-co", "2026-04-15"
        )
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        outfall_campaigns.create_campaign(
            store,
            ACTOR,
            "CAMP2",
            "OF1",
            "Backwards",
            "repair",
            "marine-team",
            "2026-05-10",
            "2026-05-01",
        )
    assert exc.value.code == "invalid_input"


def test_tide_windows_overlap_and_utilisation(store: Store, plant: dict[str, object]) -> None:
    from settlepoint import outfall_tide

    seed_outfall(store)
    window = outfall_tide.create_window(
        store,
        ACTOR,
        "TW1",
        "OF1",
        "2026-03-05T02:00:00Z",
        "2026-03-05T08:00:00Z",
        "ebb",
        6000.0,
        window_tide_height_m=4.2,
    )
    assert window["status"] == "planned"
    assert window["duration_hours"] == 6.0
    assert window["planned_rate_m3_h"] == 1000.0
    assert window["utilisation_pct"] is None
    with pytest.raises(DomainError) as exc:
        outfall_tide.create_window(
            store,
            ACTOR,
            "TW2",
            "OF1",
            "2026-03-05T07:00:00Z",
            "2026-03-05T10:00:00Z",
            "ebb",
            1000.0,
        )
    assert exc.value.code == "conflict"
    adjacent = outfall_tide.create_window(
        store,
        ACTOR,
        "TW2",
        "OF1",
        "2026-03-05T08:00:00Z",
        "2026-03-05T11:00:00Z",
        "low_water",
        3000.0,
    )
    assert adjacent["duration_hours"] == 3.0
    with pytest.raises(DomainError) as exc:
        outfall_tide.set_window_status(store, ACTOR, "TW1", "complete")
    assert exc.value.code == "invalid_input"
    done = outfall_tide.set_window_status(
        store, ACTOR, "TW1", "complete", window_actual_volume_m3=5400.0
    )
    assert done["utilisation_pct"] == 90.0
    assert done["volume_variance_m3"] == -600.0
    assert done["actual_rate_m3_h"] == 900.0
    missed = outfall_tide.set_window_status(store, ACTOR, "TW2", "missed")
    assert missed["status"] == "missed"
    assert [row["code"] for row in outfall_tide.list_windows(store, "OF1", None, "complete")] == [
        "TW1"
    ]
    with pytest.raises(DomainError) as exc:
        outfall_tide.create_window(
            store,
            ACTOR,
            "TW3",
            "OF1",
            "2026-03-06T08:00:00Z",
            "2026-03-06T02:00:00Z",
            "ebb",
            1000.0,
        )
    assert exc.value.code == "invalid_input"
