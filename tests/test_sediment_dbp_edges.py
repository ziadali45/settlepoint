"""Edge cases for sediment and DBP refusal and watchlist paths."""

from __future__ import annotations

from settlepoint import (
    cleansing_packages,
    dbp,
    dbp_investigations,
    dbp_reports,
    sediment_dbp_reports,
    sediment_mgmt,
    sediment_surveys,
)
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_dbp import seed_results, species
from tests.test_flushing import expect, seed_network
from tests.test_sediment_mgmt import seed_campaigns


def test_sediment_edge_paths(store: Store, plant: dict[str, object]) -> None:
    seed_network(store)
    seed_campaigns(store)
    sediment_mgmt.set_campaign_status(store, ACTOR, "C2", "active")
    sediment_mgmt.set_campaign_status(store, ACTOR, "C2", "complete")
    expect(
        "conflict",
        lambda: sediment_surveys.record_survey(
            store, ACTOR, "S9", "C2", "P1", "2026-01-20", 10.0, 2, 10.0
        ),
    )
    sediment_mgmt.create_campaign(
        store, ACTOR, "C3", "NE", "Summer", "2026-06-01", "2026-06-30", "sonar", 1
    )
    expect(
        "duplicate",
        lambda: sediment_surveys.record_survey(
            store, ACTOR, "S1", "C3", "P1", "2026-06-15", 10.0, 2, 10.0
        ),
    )
    sediment_surveys.record_survey(store, ACTOR, "S5", "C3", "P2", "2026-06-15", 70.0, 4, 50.0)
    accumulation = sediment_mgmt.accumulation(store, "NE", "2026-07-01")
    p2 = next(p for p in accumulation["pipes"] if p["pipe_code"] == "P2")
    assert p2["depth_pct_of_diameter"] == 35.0
    assert p2["months_to_action"] == 0.0
    watch = sediment_dbp_reports.sediment_watchlist(store, None, "2026-07-01")
    assert watch["partial"] is True
    assert "P2" in [p["pipe_code"] for p in watch["pipes"]]


def test_package_edge_paths(store: Store, plant: dict[str, object]) -> None:
    seed_network(store)
    seed_campaigns(store)
    cleansing_packages.create_package(store, ACTOR, "PK1", "NE", "Cleanse", "2026-02-10", "jetting")
    expect("conflict", lambda: cleansing_packages.add_package_item(store, ACTOR, "PK1", "P3", 1))
    cleansing_packages.add_package_item(store, ACTOR, "PK1", "P1", 1)
    expect("conflict", lambda: cleansing_packages.add_package_item(store, ACTOR, "PK1", "P2", 1))
    expect(
        "invalid_input",
        lambda: cleansing_packages.verify_package_item(
            store, ACTOR, "PK1", "P1", "2026-02-11", 400.0, 5.0
        ),
    )
    package = cleansing_packages.verify_package_item(
        store, ACTOR, "PK1", "P1", "2026-02-11", 60.0, 0.0
    )
    assert "sediment_increased" in package["items"][0]["problems"]
    cleansing_packages.set_package_status(store, ACTOR, "PK1", "cancelled")
    expect("conflict", lambda: cleansing_packages.add_package_item(store, ACTOR, "PK1", "P2", 2))
    expect(
        "conflict",
        lambda: cleansing_packages.verify_package_item(
            store, ACTOR, "PK1", "P1", "2026-02-12", 10.0, 5.0
        ),
    )


def test_dbp_edge_paths(store: Store, plant: dict[str, object]) -> None:
    seed_results(store)
    dbp.create_location(store, ACTOR, "LOC9", "NORTH", "Tank outlet", "storage", 30)
    dbp.record_result(
        store, ACTOR, "R9", "LOC9", "2026-01-01", 4.0, 2.0, 8.0, **species(100.0, 70.0)
    )
    average = dbp_reports.lraa(store, "LOC9", "2026-02-01")
    assert average["problems"] == ["tthm_lraa_above_limit", "haa5_lraa_above_limit"]
    assert average["compliant"] is False
    dbp.create_location(store, ACTOR, "LOC2", "NORTH", "New tap", "distribution", 90)
    dbp_investigations.create_investigation(
        store, ACTOR, "INV2", "LOC2", "2026-01-15", "watchlist", "sam"
    )
    watch = sediment_dbp_reports.dbp_watchlist(store, "2026-02-01")
    entry = next(loc for loc in watch["locations"] if loc["location_code"] == "LOC2")
    assert entry["reasons"] == ["no_results", "open_investigation"]
    assert entry["open_investigations"] == ["INV2"]
