"""Storm compliance returns: targets, snapshots, workflow, reports."""

from __future__ import annotations

import pytest

from settlepoint import network, network_overflows, storm_compliance, storm_compliance_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR

FEB = ("2026-02-01", "2026-02-28")


def _seed(store: Store) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    network.create_catchment(store, ACTOR, "SW", "NORTH", "South West", 50.0, 4000)
    storm_compliance.create_target(
        store, ACTOR, "TNE", "NE", "2026-01-01", 5, 20.0, effective_to="2026-12-31"
    )
    storm_compliance.create_target(store, ACTOR, "TSW", "SW", "2026-01-01", 2, 10.0)
    for day in range(1, 29):
        storm_compliance.record_monitor_day(store, ACTOR, "NE", f"2026-02-{day:02d}", 2.0, 100.0)
        storm_compliance.record_monitor_day(
            store, ACTOR, "SW", f"2026-02-{day:02d}", 1.0, 50.0, gauge_status="degraded"
        )
    spills = [
        ("OV1", "NE", "2026-02-03T01:00:00Z", "2026-02-03T03:00:00Z", "heavy_rainfall", 100.0),
        ("OV2", "NE", "2026-02-05T01:00:00Z", "2026-02-05T04:00:00Z", "heavy_rainfall", 200.0),
        ("OV3", "NE", "2026-02-07T01:00:00Z", "2026-02-07T06:00:00Z", "heavy_rainfall", 300.0),
        ("OV4", "NE", "2026-02-09T01:00:00Z", "2026-02-09T02:00:00Z", "blockage", 50.0),
        ("OV5", "SW", "2026-02-11T01:00:00Z", "2026-02-11T05:00:00Z", "heavy_rainfall", 80.0),
        ("OV6", "SW", "2026-02-13T01:00:00Z", "2026-02-13T02:00:00Z", "capacity_exceeded", 20.0),
    ]
    for code, catchment, started, ended, cause, volume in spills:
        network_overflows.create_overflow(
            store, ACTOR, code, catchment, started, cause, volume, ended_at=ended
        )


def test_classification_and_rainfall_adjustment_exact(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store)
    north = storm_compliance_reports.classification_report(store, "NE", *FEB)
    assert north["spills"] == 4
    assert north["dry_spills"] == 1
    assert north["total_duration_hours"] == 11.0
    assert north["longest_duration_hours"] == 5.0
    assert north["volume_m3"] == 650.0
    assert north["rainfall_mm"] == 56.0
    assert north["completeness_pct"] == 100.0
    assert north["spills_per_100mm"] == 7.1429
    assert north["classification"] == "breach"
    assert north["headroom"] == {"spills": 1, "duration_hours": 9.0, "dry_spills": -1}
    assert north["partial"] is False
    south = storm_compliance_reports.classification_report(store, "SW", *FEB)
    assert south["classification"] == "at_risk"
    assert south["completeness_pct"] == 50.0
    assert south["partial"] is True
    adjusted = storm_compliance_reports.rainfall_adjusted(store, "NORTH", *FEB)
    assert adjusted["total_spills"] == 6
    assert adjusted["total_dry_spills"] == 1
    assert adjusted["mean_rainfall_mm"] == 42.0
    assert adjusted["spills_per_100mm"] == 14.2857
    assert adjusted["duration_per_100mm"] == 38.0952
    assert adjusted["worst_catchment"] == "NE"
    assert adjusted["partial"] is True
    summary = storm_compliance_reports.summary(store, "NORTH", *FEB)
    assert summary["classifications"] == {
        "compliant": 0,
        "at_risk": 1,
        "breach": 1,
        "unclassified": 0,
    }
    assert summary["mean_completeness_pct"] == 75.0


def test_target_overlap_and_monitor_validation(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_target(store, ACTOR, "TNE2", "NE", "2026-06-01", 3, 9.0)
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        storm_compliance.record_monitor_day(store, ACTOR, "NE", "2026-03-01", 1.0, 50.0)
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        storm_compliance.record_monitor_day(
            store, ACTOR, "NE", "2026-03-01", 1.0, 10.0, gauge_status="offline"
        )
    assert exc.value.code == "invalid_input"
    targets = [row["code"] for row in storm_compliance.list_targets(store, plant_code="NORTH")]
    assert targets == ["TNE", "TSW"]
    assert storm_compliance.get_target(store, "TNE")["plant_code"] == "NORTH"
    assert storm_compliance.target_in_force(store, "NE", "2025-12-31") is None
    days = storm_compliance.list_monitor_days(store, "NE", since="2026-02-01", until="2026-02-02")
    assert [row["read_on"] for row in days] == ["2026-02-01", "2026-02-02"]
    assert storm_compliance.classify(0, 0.0, 0, None) == "unclassified"
    target = {"max_spills": 10, "max_duration_hours": 100.0, "max_dry_spills": 2}
    assert storm_compliance.classify(7, 10.0, 0, target) == "compliant"
    assert storm_compliance.classify(8, 10.0, 0, target) == "at_risk"
    assert storm_compliance.classify(11, 10.0, 0, target) == "breach"
