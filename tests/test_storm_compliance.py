"""Storm compliance returns: targets, snapshots, workflow, reports."""

from __future__ import annotations

import pathlib

import pytest

from settlepoint import (
    csv_export,
    network,
    network_overflows,
    storm_compliance,
    storm_compliance_reports,
    storm_compliance_workflow,
    storm_investigations,
)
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


def test_return_workflow_freeze_checks_signoff_submit(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store)
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store, ACTOR, "BAD", "NORTH", "monthly", "2026-02-02", "2026-02-28", "2026-03-31"
        )
    assert exc.value.code == "invalid_input"
    period = storm_compliance.create_period(
        store, ACTOR, "RET26-02", "NORTH", "monthly", *FEB, "2026-03-31"
    )
    assert period["status"] == "draft"
    assert period["partial"] is True
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store, ACTOR, "RET26-02B", "NORTH", "monthly", *FEB, "2026-03-31"
        )
    assert exc.value.code == "conflict"
    frozen = storm_compliance_workflow.freeze_period(store, ACTOR, "RET26-02")
    assert frozen["status"] == "prepared"
    assert frozen["prepared_by"] == ACTOR
    assert frozen["total_spills"] == 6
    assert frozen["classifications"]["breach"] == 1
    assert [check["status"] for check in frozen["checks"]] == ["pending"] * 5
    snapshots = {snap["catchment_code"]: snap for snap in frozen["snapshots"]}
    assert snapshots["NE"]["classification"] == "breach"
    assert snapshots["SW"]["completeness_pct"] == 50.0
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.freeze_period(store, ACTOR, "RET26-02")
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.sign_off_period(store, "bob", "RET26-02")
    assert exc.value.code == "conflict"
    for key in storm_compliance_workflow.CHECK_KEYS:
        if key == "monitor_coverage_reviewed":
            storm_compliance_workflow.set_check(
                store, ACTOR, "RET26-02", key, "waived", note="SW gauge degraded, disclosed"
            )
        else:
            storm_compliance_workflow.set_check(
                store, ACTOR, "RET26-02", key, "pass", checked_on="2026-03-05"
            )
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.sign_off_period(store, ACTOR, "RET26-02")
    assert exc.value.code == "conflict"
    signed = storm_compliance_workflow.sign_off_period(
        store, "bob", "RET26-02", signed_off_on="2026-03-10"
    )
    assert signed["status"] == "signed_off"
    score = storm_compliance_reports.completeness_report(store, "RET26-02")
    assert score["score_pct"] == 87.5
    assert score["checks_resolved"] == 5
    assert score["partial"] is True
    submitted = storm_compliance_workflow.submit_period(
        store, "bob", "RET26-02", submitted_on="2026-04-02"
    )
    assert submitted["submitted_late"] is True
    listed = storm_compliance.list_periods(store, "NORTH", status="submitted")
    assert [row["code"] for row in listed] == ["RET26-02"]


def test_supersede_and_replace_period(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    storm_compliance.create_period(store, ACTOR, "RET1", "NORTH", "monthly", *FEB, "2026-03-31")
    storm_compliance_workflow.freeze_period(store, ACTOR, "RET1")
    superseded = storm_compliance_workflow.supersede_period(
        store, ACTOR, "RET1", note="late event found"
    )
    assert superseded["status"] == "superseded"
    assert len(superseded["snapshots"]) == 2
    replacement = storm_compliance.create_period(
        store, ACTOR, "RET2", "NORTH", "monthly", *FEB, "2026-03-31", supersedes="RET1"
    )
    assert replacement["status"] == "draft"
    assert storm_compliance.get_period(store, "RET1")["superseded_by"] == "RET2"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.supersede_period(store, ACTOR, "RET1")
    assert exc.value.code == "conflict"
    annual = storm_compliance.create_period(
        store, ACTOR, "RET26", "NORTH", "annual", "2026-01-01", "2026-12-31", "2027-01-31"
    )
    assert annual["kind"] == "annual"


def test_dry_spill_investigation_lifecycle(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    with pytest.raises(DomainError) as exc:
        storm_investigations.open_investigation(
            store, ACTOR, "INVX", "OV1", "2026-02-10", "2026-02-20"
        )
    assert exc.value.code == "conflict"
    case = storm_investigations.open_investigation(
        store, ACTOR, "INV1", "OV4", "2026-02-10", "2026-02-20", owner="sam"
    )
    assert case["catchment_code"] == "NE"
    assert case["partial"] is False
    with pytest.raises(DomainError) as exc:
        storm_investigations.open_investigation(
            store, ACTOR, "INV2", "OV4", "2026-02-11", "2026-02-21"
        )
    assert exc.value.code == "conflict"
    overdue = storm_investigations.get_investigation(store, "INV1", as_of="2026-02-25")
    assert overdue["overdue"] is True
    assert overdue["age_days"] == 15
    storm_investigations.transition_investigation(store, ACTOR, "INV1", "investigating")
    with pytest.raises(DomainError) as exc:
        storm_investigations.transition_investigation(store, ACTOR, "INV1", "root_cause_found")
    assert exc.value.code == "invalid_input"
    storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "root_cause_found", root_cause="blockage"
    )
    with pytest.raises(DomainError) as exc:
        storm_investigations.transition_investigation(store, ACTOR, "INV1", "closed")
    assert exc.value.code == "invalid_input"
    closed = storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "closed", finding="Fatberg cleared and jetted", closed_on="2026-02-18"
    )
    assert closed["status"] == "closed"
    assert closed["age_days"] == 8
    assert [row["code"] for row in storm_investigations.list_investigations(store)] == ["INV1"]


def test_watchlist_dry_spills_and_trend(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    dry = storm_compliance_reports.dry_spills(store, "NORTH", *FEB)
    assert dry["dry_spills"] == 1
    assert dry["uninvestigated_codes"] == ["OV4"]
    assert dry["partial"] is True
    watch = storm_compliance_reports.watchlist(store, "NORTH", *FEB, as_of="2026-03-01")
    kinds = [item["kind"] for item in watch["items"]]
    assert kinds == [
        "classification_breach",
        "uninvestigated_dry_spill",
        "classification_at_risk",
        "monitor_coverage",
    ]
    assert watch["count"] == 4
    trend = storm_compliance_reports.trend(store, "NORTH")
    assert trend["total_spills"] == 6
    assert trend["months"][0]["month"] == "2026-02"
    assert trend["months"][0]["dry_spills"] == 1
    assert trend["months"][0]["mean_rainfall_mm"] == 42.0
    assert trend["months"][0]["spills_per_100mm"] == 14.2857
    compared = storm_compliance_reports.catchment_compare(store, "NORTH", *FEB)
    assert compared["best_catchment"] == "NE"
    assert compared["worst_catchment"] == "SW"
    plants = storm_compliance_reports.compare(store, *FEB)
    assert plants["best_rainfall_adjusted"] == "NORTH"
    assert plants["partial"] is True


def test_year_on_year_and_missing_duration(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    network_overflows.create_overflow(
        store,
        ACTOR,
        "OV0",
        "NE",
        "2025-06-01T01:00:00Z",
        "heavy_rainfall",
        10.0,
        ended_at="2025-06-01T02:00:00Z",
    )
    for day in range(1, 29):
        storm_compliance.record_monitor_day(store, ACTOR, "NE", f"2025-02-{day:02d}", 4.0, 100.0)
        storm_compliance.record_monitor_day(store, ACTOR, "SW", f"2025-02-{day:02d}", 4.0, 100.0)
    report = storm_compliance_reports.year_on_year(store, "NORTH", 2026)
    assert report["current"]["total_spills"] == 6
    assert report["previous"]["total_spills"] == 1
    assert report["spills_delta"] == 5
    assert report["previous"]["mean_rainfall_mm"] == 112.0
    assert report["improved"] is False
    network_overflows.create_overflow(
        store, ACTOR, "OVOPEN", "SW", "2026-02-20T01:00:00Z", "heavy_rainfall", 5.0
    )
    south = storm_compliance_reports.classification_report(store, "SW", *FEB)
    assert south["missing_duration"] == 1
    assert south["open_spills"] == 1
    assert south["partial"] is True
    watch = storm_compliance_reports.watchlist(store, "NORTH", *FEB, as_of="2026-03-01")
    assert "missing_duration" in [item["kind"] for item in watch["items"]]


def test_unclassified_and_empty_reports(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    report = storm_compliance_reports.classification_report(store, "NE", *FEB)
    assert report["classification"] == "unclassified"
    assert report["spills_per_100mm"] is None
    assert report["partial"] is True
    period = storm_compliance.create_period(
        store, ACTOR, "RET1", "NORTH", "monthly", *FEB, "2026-03-31"
    )
    score = storm_compliance_reports.completeness_report(store, "RET1")
    assert score["score_pct"] is None
    assert score["partial"] is True
    assert period["mean_completeness_pct"] is None
    trend = storm_compliance_reports.trend(store, "NORTH")
    assert trend["months"] == []
    assert trend["partial"] is True
    with pytest.raises(DomainError) as exc:
        storm_compliance_reports.year_on_year(store, "NORTH", 1999)
    assert exc.value.code == "invalid_input"


def test_storm_csv_datasets_export(
    store: Store, plant: dict[str, object], tmp_path: pathlib.Path
) -> None:
    _seed(store)
    storm_compliance.create_period(store, ACTOR, "RET1", "NORTH", "monthly", *FEB, "2026-03-31")
    storm_compliance_workflow.freeze_period(store, ACTOR, "RET1")
    storm_investigations.open_investigation(
        store, ACTOR, "INV1", "OV4", "2026-02-10", "2026-02-20", owner="sam"
    )
    root = tmp_path
    snapshots = csv_export.export_csv(store, "storm_return_snapshots", root / "snap.csv", "NORTH")
    assert snapshots["rows"] == 2
    assert "NE,TNE,4,1" in (root / "snap.csv").read_text(encoding="utf-8")
    monitors = csv_export.export_csv(store, "storm_monitor_days", root / "mon.csv", "NORTH", *FEB)
    assert monitors["rows"] == 56
    cases = csv_export.export_csv(store, "storm_investigations", root / "inv.csv", "NORTH")
    assert cases["rows"] == 1
    assert "INV1,OV4" in (root / "inv.csv").read_text(encoding="utf-8")


def test_validation_edges(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_target(
            store, ACTOR, "T1", "NE", "2026-02-01", 1, 1.0, effective_to="2026-01-01"
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        storm_compliance.record_monitor_day(store, ACTOR, "NE", "2026-02-01", 1.0, 101.0)
    assert exc.value.code == "invalid_input"
    offline = storm_compliance.record_monitor_day(
        store, ACTOR, "NE", "2026-02-01", 0.0, 0.0, gauge_status="offline"
    )
    assert offline["partial"] is True
    corrected = storm_compliance.record_monitor_day(store, ACTOR, "NE", "2026-02-01", 3.0, 100.0)
    assert corrected["rainfall_mm"] == 3.0
    assert len(storm_compliance.list_monitor_days(store, plant_code="NORTH")) == 1
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(store, ACTOR, "R1", "NORTH", "monthly", *FEB, "2026-02-27")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store, ACTOR, "R1", "NORTH", "annual", "2026-02-01", "2026-12-31", "2027-01-31"
        )
    assert exc.value.code == "invalid_input"
    storm_compliance.create_period(store, ACTOR, "R1", "NORTH", "monthly", *FEB, "2026-03-31")
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store,
            ACTOR,
            "R2",
            "NORTH",
            "monthly",
            "2026-03-01",
            "2026-03-31",
            "2026-04-30",
            supersedes="R1",
        )
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.set_check(store, ACTOR, "R1", "events_reconciled", "pass")
    assert exc.value.code == "conflict"
    storm_compliance_workflow.freeze_period(store, ACTOR, "R1")
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.set_check(store, ACTOR, "R1", "events_reconciled", "waived")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.set_check(
            store, ACTOR, "R1", "events_reconciled", "pass", checked_on="2026-02-01"
        )
    assert exc.value.code == "invalid_input"
    reset = storm_compliance_workflow.set_check(store, ACTOR, "R1", "events_reconciled", "pending")
    assert reset["checks"][1]["status"] == "pending"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.submit_period(store, ACTOR, "R1")
    assert exc.value.code == "conflict"


def test_freeze_without_catchments_and_default_dates(
    store: Store, plant: dict[str, object]
) -> None:
    storm_compliance.create_period(store, ACTOR, "R1", "NORTH", "monthly", *FEB, "2026-03-31")
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.freeze_period(store, ACTOR, "R1")
    assert exc.value.code == "conflict"
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    storm_compliance_workflow.freeze_period(store, ACTOR, "R1")
    for key in storm_compliance_workflow.CHECK_KEYS:
        storm_compliance_workflow.set_check(store, ACTOR, "R1", key, "pass")
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.sign_off_period(store, "bob", "R1", signed_off_on="2026-02-01")
    assert exc.value.code == "invalid_input"
    signed = storm_compliance_workflow.sign_off_period(store, "bob", "R1")
    assert signed["signed_off_on"] is not None
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.submit_period(store, "bob", "R1", submitted_on="2020-01-01")
    assert exc.value.code == "invalid_input"
    submitted = storm_compliance_workflow.submit_period(store, "bob", "R1")
    assert submitted["status"] == "submitted"
    with pytest.raises(DomainError) as exc:
        storm_compliance_workflow.sign_off_period(store, "bob", "R1")
    assert exc.value.code == "conflict"


def test_investigation_escalation_and_overdue_watchlist(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store)
    case = storm_investigations.open_investigation(
        store, ACTOR, "INV1", "OV4", "2026-02-10", "2026-02-20"
    )
    assert case["partial"] is True
    escalated = storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "escalated", owner="lee"
    )
    assert escalated["owner"] == "lee"
    storm_investigations.transition_investigation(store, ACTOR, "INV1", "investigating")
    storm_compliance.create_period(store, ACTOR, "R1", "NORTH", "monthly", *FEB, "2026-03-31")
    watch = storm_compliance_reports.watchlist(store, "NORTH", *FEB, as_of="2026-04-15")
    kinds = [item["kind"] for item in watch["items"]]
    assert "overdue_investigation" in kinds
    assert "overdue_return" in kinds
    assert watch["items"][0]["kind"] in ("classification_breach", "overdue_return")
    with pytest.raises(DomainError) as exc:
        storm_investigations.transition_investigation(
            store,
            ACTOR,
            "INV1",
            "closed",
            root_cause="blockage",
            finding="done",
            closed_on="2026-02-01",
        )
    assert exc.value.code == "invalid_transition"
    storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "root_cause_found", root_cause="blockage"
    )
    storm_investigations.transition_investigation(store, ACTOR, "INV1", "action_agreed")
    closed = storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "closed", finding="Jetting programme agreed"
    )
    assert closed["closed_on"] is not None
    reopened = storm_investigations.open_investigation(
        store, ACTOR, "INV2", "OV4", "2026-03-01", "2026-03-10", owner="sam"
    )
    assert reopened["status"] == "open"


def test_empty_plant_reports(store: Store, plant: dict[str, object]) -> None:
    adjusted = storm_compliance_reports.rainfall_adjusted(store, "NORTH", *FEB)
    assert adjusted["catchments"] == []
    assert adjusted["mean_rainfall_mm"] is None
    assert adjusted["spills_per_100mm"] is None
    assert adjusted["partial"] is True
    compared = storm_compliance_reports.catchment_compare(store, "NORTH", *FEB)
    assert compared["best_catchment"] is None
    assert compared["worst_catchment"] is None
    summary = storm_compliance_reports.summary(store, "NORTH", *FEB)
    assert summary["return_periods"] == 0
    assert summary["mean_completeness_pct"] is None
    report = storm_compliance_reports.year_on_year(store, "NORTH", 2026)
    assert report["spills_per_100mm_delta"] is None
    assert report["improved"] is False
    dry = storm_compliance_reports.dry_spills(store, "NORTH", *FEB)
    assert dry["dry_spills"] == 0
    assert dry["partial"] is False


def test_replacement_and_investigation_date_edges(store: Store, plant: dict[str, object]) -> None:
    _seed(store)
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store, ACTOR, "RX", "NORTH", "monthly", "2026-02-28", "2026-02-01", "2026-03-31"
        )
    assert exc.value.code == "invalid_input"
    storm_compliance.create_period(
        store, ACTOR, "RANN", "NORTH", "annual", "2026-01-01", "2026-12-31", "2027-01-31"
    )
    storm_compliance_workflow.supersede_period(store, ACTOR, "RANN")
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store, ACTOR, "RFEB", "NORTH", "monthly", *FEB, "2026-03-31", supersedes="RANN"
        )
    assert exc.value.code == "conflict"
    storm_compliance.create_period(store, ACTOR, "RFEB", "NORTH", "monthly", *FEB, "2026-03-31")
    storm_compliance_workflow.supersede_period(store, ACTOR, "RFEB")
    with pytest.raises(DomainError) as exc:
        storm_compliance.create_period(
            store,
            ACTOR,
            "RMAR",
            "NORTH",
            "monthly",
            "2026-03-01",
            "2026-03-31",
            "2026-04-30",
            supersedes="RFEB",
        )
    assert exc.value.code == "conflict"
    with pytest.raises(DomainError) as exc:
        storm_investigations.open_investigation(
            store, ACTOR, "INV1", "OV4", "2026-02-10", "2026-02-09"
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        storm_investigations.open_investigation(
            store, ACTOR, "INV1", "OV4", "2026-02-01", "2026-02-20"
        )
    assert exc.value.code == "invalid_input"
    storm_investigations.open_investigation(
        store, ACTOR, "INV1", "OV4", "2026-02-10", "2026-02-20", owner="sam"
    )
    storm_investigations.transition_investigation(store, ACTOR, "INV1", "investigating")
    storm_investigations.transition_investigation(
        store, ACTOR, "INV1", "root_cause_found", root_cause="blockage"
    )
    with pytest.raises(DomainError) as exc:
        storm_investigations.transition_investigation(
            store, ACTOR, "INV1", "closed", finding="done", closed_on="2026-02-01"
        )
    assert exc.value.code == "invalid_input"
