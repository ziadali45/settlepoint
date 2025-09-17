"""Sediment campaigns, accumulation, prioritisation and packages."""

from __future__ import annotations

import pytest

from settlepoint import (
    cleansing_packages,
    network,
    network_assets,
    network_overflows,
    sediment_dbp_reports,
    sediment_mgmt,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def expect(code: str, fn: object) -> None:
    with pytest.raises(DomainError) as exc:
        fn()  # type: ignore[operator]
    assert exc.value.code == code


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


def seed_campaigns(store: Store) -> None:
    sediment_mgmt.create_campaign(
        store, ACTOR, "C1", "NE", "Winter 2025", "2025-01-01", "2025-01-31", "sonar", 2
    )
    sediment_mgmt.record_survey(store, ACTOR, "S1", "C1", "P1", "2025-01-15", 30.0, 2, 100.0)
    sediment_mgmt.record_survey(store, ACTOR, "S2", "C1", "P2", "2025-01-15", 60.0, 4, 50.0)
    sediment_mgmt.create_campaign(
        store, ACTOR, "C2", "NE", "Winter 2026", "2026-01-01", "2026-01-31", "cctv", 2
    )
    sediment_mgmt.record_survey(store, ACTOR, "S3", "C2", "P1", "2026-01-15", 45.0, 3, 100.0)
    sediment_mgmt.record_survey(store, ACTOR, "S4", "C2", "P2", "2026-01-15", 50.0, 3, 50.0)
    for code, manhole, started in (
        ("OV1", "MH2", "2025-06-01T08:00:00Z"),
        ("OV2", "MH2", "2025-07-01T08:00:00Z"),
        ("OV3", "MH3", "2025-08-01T08:00:00Z"),
    ):
        network_overflows.create_overflow(
            store, ACTOR, code, "NE", started, "blockage", 5.0, manhole_code=manhole
        )


@pytest.fixture()
def surveyed(store: Store, plant: dict[str, object]) -> Store:
    seed_network(store)
    seed_campaigns(store)
    return store


def test_campaign_and_survey_values(surveyed: Store) -> None:
    campaign = sediment_mgmt.get_campaign(surveyed, "C1")
    assert campaign["surveyed_pipes"] == 2
    assert campaign["coverage_pct"] == 100.0
    assert campaign["mean_depth_pct"] == 20.0
    assert campaign["surveyed_length_m"] == 150.0
    assert [c["code"] for c in sediment_mgmt.list_campaigns(surveyed, "NE")] == ["C1", "C2"]
    surveys = sediment_mgmt.list_surveys(surveyed, "C1")
    assert surveys[0]["depth_pct_of_diameter"] == 10.0
    assert surveys[0]["acceptable"] is True
    assert surveys[1]["band"] == "heavy"
    assert surveys[1]["problems"] == ["heavy_sediment", "high_sediment_grade"]
    assert sediment_mgmt.set_campaign_status(surveyed, ACTOR, "C1", "active")["status"] == "active"
    assert (
        sediment_mgmt.set_campaign_status(surveyed, ACTOR, "C1", "complete")["status"] == "complete"
    )
    expect(
        "invalid_transition",
        lambda: sediment_mgmt.set_campaign_status(surveyed, ACTOR, "C1", "active"),
    )
    expect("not_found", lambda: sediment_mgmt.get_campaign(surveyed, "NOPE"))


def test_accumulation_rates(surveyed: Store) -> None:
    result = sediment_mgmt.accumulation(surveyed, "NE", "2026-02-01")
    assert result["action_bore_pct"] == 30.0
    assert result["partial"] is False
    assert result["rated_pipes"] == 2
    p1, p2 = result["pipes"]
    assert p1["rate_mm_per_year"] == 15.01
    assert p1["rate_pct_per_year"] == 5.003
    assert p1["months_to_action"] == 36.0
    assert p2["rate_mm_per_year"] == -10.007
    assert p2["months_to_action"] is None
    early = sediment_mgmt.accumulation(surveyed, "NE", "2025-02-01")
    assert early["partial"] is True
    assert early["pipes"][1]["months_to_action"] is None
    empty = sediment_mgmt.accumulation(surveyed, "SW", "2026-02-01")
    assert empty["pipes"] == []
    assert empty["partial"] is True
    assert empty["mean_rate_mm_per_year"] is None


def test_prioritise_scores_and_watchlist(surveyed: Store) -> None:
    result = sediment_mgmt.prioritise(surveyed, "NE", "2026-02-01")
    assert result["weights"] == {
        "bore_loss": 45.0,
        "gradient": 20.0,
        "diameter": 15.0,
        "blockages": 20.0,
    }
    assert result["partial"] is False
    assert result["watch_pipes"] == ["P2"]
    p2, p1 = result["pipes"]
    assert p2["components"] == {
        "bore_loss": 22.5,
        "gradient": 19.0,
        "diameter": 15.0,
        "blockages": 15.0,
    }
    assert p2["priority_score"] == 71.5
    assert p2["priority_band"] == "high"
    assert p1["priority_score"] == 48.83
    assert p1["blockages_1095d"] == 2
    unsurveyed = sediment_mgmt.prioritise(surveyed, "SW", "2026-02-01")
    assert unsurveyed["unsurveyed_pipes"] == ["P3"]
    assert unsurveyed["partial"] is True
    watch = sediment_dbp_reports.sediment_watchlist(surveyed, "NE", "2026-02-01")
    assert [p["pipe_code"] for p in watch["pipes"]] == ["P2"]
    assert watch["partial"] is False


def test_package_verification(surveyed: Store) -> None:
    package = cleansing_packages.create_package(
        surveyed,
        ACTOR,
        "PK1",
        "NE",
        "February cleanse",
        "2026-02-10",
        "jetting",
        package_estimated_cost="1200.00",
        package_crew_hours=8.0,
    )
    assert package["estimated_cost"] == "1200.00"
    assert package["partial"] is True
    cleansing_packages.add_package_item(surveyed, ACTOR, "PK1", "P2", 1)
    package = cleansing_packages.add_package_item(surveyed, ACTOR, "PK1", "P1", 2)
    assert [i["before_depth_mm"] for i in package["items"]] == [50.0, 45.0]
    assert package["items"][0]["before_survey_code"] == "S4"
    expect(
        "conflict",
        lambda: cleansing_packages.set_package_status(surveyed, ACTOR, "PK1", "complete"),
    )
    cleansing_packages.set_package_status(surveyed, ACTOR, "PK1", "scheduled")
    cleansing_packages.set_package_status(surveyed, ACTOR, "PK1", "in_progress")
    package = cleansing_packages.verify_package_item(
        surveyed, ACTOR, "PK1", "P2", "2026-02-11", 10.0, 400.0
    )
    item = package["items"][0]
    assert item["after_pct_of_diameter"] == 5.0
    assert item["reduction_pct"] == 80.0
    assert item["verified_ok"] is True
    package = cleansing_packages.verify_package_item(
        surveyed, ACTOR, "PK1", "P1", "2026-02-11", 40.0, 10.0
    )
    assert package["items"][1]["problems"] == ["residual_above_target", "reduction_below_minimum"]
    assert package["verified_items"] == 2
    assert package["passed_items"] == 1
    assert package["removed_kg"] == 410.0
    assert package["partial"] is False
    done = cleansing_packages.set_package_status(surveyed, ACTOR, "PK1", "complete")
    assert done["status"] == "complete"
    assert [p["code"] for p in cleansing_packages.list_packages(surveyed, "NE")] == ["PK1"]


def test_sediment_reports(surveyed: Store) -> None:
    summary = sediment_dbp_reports.sediment_summary(surveyed, "NE", "2026-01-01", "2026-01-31")
    assert summary["surveys"] == 2
    assert summary["mean_depth_pct"] == 20.0
    assert summary["heavy_surveys"] == 0
    assert summary["partial"] is False
    trend = sediment_dbp_reports.sediment_trend(surveyed, "NE")
    assert [(m["month"], m["heavy_surveys"]) for m in trend["months"]] == [
        ("2025-01", 1),
        ("2026-01", 0),
    ]
    compare = sediment_dbp_reports.sediment_compare(surveyed, "2026-01-01", "2026-01-31")
    assert compare["best_catchment"] == "NE"
    assert compare["partial"] is True
    assert sediment_dbp_reports.sediment_trend(surveyed, "SW")["partial"] is True


def test_sediment_refusals(surveyed: Store) -> None:
    create = sediment_mgmt.create_campaign
    expect(
        "invalid_input",
        lambda: create(surveyed, ACTOR, "C9", "NE", "X", "2026-02-01", "2026-01-01", "sonar", 1),
    )
    expect(
        "duplicate",
        lambda: create(surveyed, ACTOR, "C1", "NE", "X", "2026-02-01", "2026-02-28", "sonar", 1),
    )
    network.create_catchment(surveyed, ACTOR, "OLD", "NORTH", "Old", 10.0)
    network.set_catchment_status(surveyed, ACTOR, "OLD", "decommissioned")
    expect(
        "conflict",
        lambda: create(surveyed, ACTOR, "C9", "OLD", "X", "2026-02-01", "2026-02-28", "sonar", 1),
    )
    survey = sediment_mgmt.record_survey
    expect(
        "invalid_input", lambda: survey(surveyed, ACTOR, "S9", "C2", "P1", "2026-03-01", 10, 2, 10)
    )
    expect("conflict", lambda: survey(surveyed, ACTOR, "S9", "C2", "P3", "2026-01-20", 10, 2, 10))
    expect(
        "invalid_input", lambda: survey(surveyed, ACTOR, "S9", "C2", "P1", "2026-01-20", 400, 2, 10)
    )
    expect(
        "invalid_input", lambda: survey(surveyed, ACTOR, "S9", "C2", "P1", "2026-01-20", 10, 2, 400)
    )
    expect("conflict", lambda: survey(surveyed, ACTOR, "S9", "C2", "P1", "2026-01-20", 10, 2, 10))
    create(surveyed, ACTOR, "C3", "NE", "Empty", "2026-03-01", "2026-03-31", "manual", 1)
    sediment_mgmt.set_campaign_status(surveyed, ACTOR, "C3", "active")
    expect("conflict", lambda: sediment_mgmt.set_campaign_status(surveyed, ACTOR, "C3", "complete"))
    cleansing_packages.create_package(
        surveyed, ACTOR, "PK9", "SW", "SW cleanse", "2026-02-10", "vacuum"
    )
    expect("conflict", lambda: cleansing_packages.add_package_item(surveyed, ACTOR, "PK9", "P3", 1))
    cleansing_packages.create_package(
        surveyed, ACTOR, "PK8", "NE", "NE cleanse", "2026-02-10", "vacuum"
    )
    cleansing_packages.add_package_item(surveyed, ACTOR, "PK8", "P1", 1)
    expect(
        "invalid_input",
        lambda: cleansing_packages.verify_package_item(
            surveyed, ACTOR, "PK8", "P1", "2026-02-01", 10.0, 5.0
        ),
    )
    expect(
        "not_found",
        lambda: cleansing_packages.verify_package_item(
            surveyed, ACTOR, "PK8", "P2", "2026-02-11", 10.0, 5.0
        ),
    )
    cleansing_packages.verify_package_item(surveyed, ACTOR, "PK8", "P1", "2026-02-11", 10.0, 5.0)
    expect(
        "conflict",
        lambda: cleansing_packages.verify_package_item(
            surveyed, ACTOR, "PK8", "P1", "2026-02-12", 5.0, 5.0
        ),
    )
