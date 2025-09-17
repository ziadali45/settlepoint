"""Sediment campaigns, accumulation, prioritisation and packages."""

from __future__ import annotations

import pytest

from settlepoint import (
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
