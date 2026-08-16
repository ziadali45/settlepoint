"""Odour dispersion: plume formula, runs, mitigations, reports."""

from __future__ import annotations

import pytest

from settlepoint import (
    odour,
    odour_dispersion,
    odour_mitigations,
    odour_receptors,
    odour_reports,
    odour_scenarios,
)
from settlepoint.errors import DomainError
from settlepoint.plants import create_plant
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed(store: Store) -> None:
    odour_dispersion.create_source(
        store,
        ACTOR,
        "INLET",
        "NORTH",
        "Inlet works",
        "inlet_works",
        10000.0,
        200.0,
        source_h2s_mg_s=50.0,
    )
    odour_receptors.create_receptor(
        store, ACTOR, "HOUSES", "NORTH", "Houses", "residential", 500.0, 90.0, 0.5
    )
    odour_dispersion.create_scenario(
        store, ACTOR, "WEST", "NORTH", "West wind", 2.0, 270.0, "d", 20.0
    )


def test_alignment_factor() -> None:
    # Wind from the west blows east (90 deg): dead-on, 60 off, upwind.
    assert odour_dispersion.alignment_factor(270.0, 90.0) == 1.0
    assert odour_dispersion.alignment_factor(270.0, 150.0) == 0.25
    assert odour_dispersion.alignment_factor(270.0, 270.0) == 0.0
    assert odour_dispersion.alignment_factor(0.0, 180.0) == 1.0


def test_predict_hand_computed() -> None:
    # Class d at 500 m: sigma_y=60, sigma_z=40, ground release.
    # C = 10000 / (pi * 2 * 60 * 40) = 0.6631 ou/m3.
    concentration, sigma_y, sigma_z = odour_dispersion.predict(10000.0, 2.0, 500.0, 0.0, "d", 1.0)
    assert round(concentration, 4) == 0.6631
    assert (sigma_y, sigma_z) == (60.0, 40.0)
    assert odour_dispersion.odour_hours_pct(0.6631, 0.5, 20.0) == 4.9193
    assert odour_dispersion.odour_hours_pct(0.5, 0.5, 20.0) == 0.0


def test_run_and_mitigation_compare(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    run = odour_scenarios.run_dispersion(
        store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01"
    )
    assert run["predicted_ou_m3"] == 0.6631
    assert run["predicted_h2s_ug_m3"] == 3.3157
    assert run["sigma_y_m"] == 60.0
    assert run["sigma_z_m"] == 40.0
    assert run["alignment"] == 1.0
    assert run["odour_hours_pct"] == 4.9204
    assert run["exceeds_threshold"] is True
    assert run["headroom_ou_m3"] == -0.1631
    odour_mitigations.create_mitigation(
        store, ACTOR, "COVER", "INLET", "cover", 75.0, mitigation_cost="12000.50"
    )
    compared = odour_mitigations.compare_mitigation(store, "R1", "COVER")
    assert compared["after_ou_m3"] == 0.1658
    assert compared["reduction_ou_m3"] == 0.4973
    assert compared["after_h2s_ug_m3"] == 0.8289
    assert compared["exceeds_after"] is False
    assert compared["odour_hours_after_pct"] == 0.0
    assert compared["cost_cents"] == 1200050
    source = odour_dispersion.get_source(store, "INLET")
    assert source["runs"] == 1
    assert source["exceeding_runs"] == 1
    receptor = odour_receptors.get_receptor(store, "HOUSES")
    assert receptor["worst_predicted_ou_m3"] == 0.6631


def test_run_refusals(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    odour_receptors.create_receptor(store, ACTOR, "FAR", "SOUTH", "Far", "school", 300.0, 0.0, 1.0)
    with pytest.raises(DomainError) as exc:
        odour_scenarios.run_dispersion(store, ACTOR, "R2", "INLET", "FAR", "WEST", "2026-03-01")
    assert exc.value.code == "invalid_input"
    odour_dispersion.set_source_status(store, ACTOR, "INLET", "retired")
    with pytest.raises(DomainError) as exc:
        odour_scenarios.run_dispersion(store, ACTOR, "R3", "INLET", "HOUSES", "WEST", "2026-03-01")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError):
        odour_dispersion.create_source(store, ACTOR, "BAD", "NORTH", "Bad", "unknown", 1.0, 1.0)
    with pytest.raises(DomainError):
        odour_receptors.create_receptor(
            store, ACTOR, "BAD2", "NORTH", "Bad", "school", 10.0, 360.0, 1.0
        )
    with pytest.raises(DomainError):
        odour_mitigations.create_mitigation(store, ACTOR, "M1", "INLET", "cover", 101.0)
    with pytest.raises(DomainError):
        odour_mitigations.create_mitigation(
            store, ACTOR, "M2", "INLET", "cover", 50.0, mitigation_status="active"
        )


def test_dispersion_reports(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    odour_scenarios.run_dispersion(store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01")
    odour.create_complaint(
        store, ACTOR, "C1", "NORTH", "2026-03-02T08:00:00Z", source="inlet_works", intensity=4
    )
    summary = odour_reports.dispersion_summary(store, "NORTH", "2026-03-01", "2026-03-31")
    assert summary["runs"] == 1
    assert summary["exceeding_runs"] == 1
    assert summary["exceedance_pct"] == 100.0
    assert summary["worst_source"] == "INLET"
    assert summary["worst_receptor"] == "HOUSES"
    assert summary["complaints"] == 1
    assert summary["open_complaints"] == 1
    assert summary["partial"] is False
    assert odour_dispersion.get_source(store, "INLET")["open_complaints"] == 1
    trend = odour_reports.dispersion_trend(store, "NORTH")
    assert trend["months"][0]["month"] == "2026-03"
    assert trend["months"][0]["exceedance_pct"] == 100.0
    compared = odour_reports.compare_dispersion(store, "2026-03-01", "2026-03-31")
    assert compared["plants"][0]["plant_code"] == "NORTH"
    assert compared["partial"] is False
    empty = odour_reports.dispersion_summary(store, "NORTH", "2026-04-01", "2026-04-30")
    assert empty["partial"] is True
    assert empty["exceedance_pct"] is None
