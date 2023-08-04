"""Cross-entity reports and the audit trail."""

from __future__ import annotations

from settlepoint import (
    actions,
    alarms,
    certifications,
    chemicals,
    compliance,
    maintenance,
    network,
    network_assets,
    network_events,
    network_overflows,
    people,
    reports,
    sampling,
)
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_plant_report_aggregates(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect")
    maintenance.create_incident(store, ACTOR, "INC1", "NORTH", "Spill", severity="critical")
    report = reports.plant_report(store, "NORTH")
    assert report["plant"]["code"] == "NORTH"
    assert report["counts"]["open_work_orders"] == 1
    assert report["counts"]["open_critical_incidents"] == 1
    assert report["compliance"]["compliant"] is True


def test_operations_digest_collects_attention_items(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Late", due_on="2026-01-01")
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric", "kg", reorder_level=10.0)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 5.0)
    compliance.create_permit(store, ACTOR, "PER1", "NORTH", "Agency", "2025-01-01", "2026-02-01")
    digest = reports.operations_digest(store, "2026-01-15")
    assert len(digest["overdue_work_orders"]) == 1
    assert len(digest["reorder_alerts"]) == 1
    # Permit expiry window is relative to today, so only assert the key exists
    # with a list; attention count covers at least the two seeded items.
    assert isinstance(digest["permits_expiring_within_90_days"], list)
    assert digest["attention_count"] >= 2


def test_digest_includes_network_attention(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.set_manhole_status(store, ACTOR, "MH1", "blocked")
    network_overflows.create_overflow(
        store, ACTOR, "CSO1", "NE", "2026-03-01T02:00:00Z", "blockage"
    )
    digest = reports.operations_digest(store, "2026-03-02")
    assert [row["code"] for row in digest["open_overflows"]] == ["CSO1"]
    assert [row["code"] for row in digest["blocked_manholes"]] == ["MH1"]
    assert digest["inspections_due"] == []
    assert digest["attention_count"] >= 2


def test_network_summary_aggregates(store: Store, plant: dict[str, object]) -> None:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 1000)
    network_assets.create_manhole(store, ACTOR, "MH1", "NE", 3.2, 52.4, 49.2)
    network_assets.create_manhole(store, ACTOR, "MH2", "NE", 3.4, 51.8, 48.4)
    network_assets.set_manhole_status(store, ACTOR, "MH2", "blocked")
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 80.0, "clay")
    network_events.create_inspection(store, ACTOR, "I1", "P1", "2026-01-01", "cctv", 4, "sam")
    network_overflows.create_overflow(
        store, ACTOR, "CSO1", "NE", "2026-03-01T02:00:00Z", "blockage", estimated_volume_m3=25.0
    )
    summary = reports.network_summary(store)
    assert summary["counts"]["catchments"] == 1
    assert summary["counts"]["manholes"] == 2
    assert summary["counts"]["blocked_manholes"] == 1
    assert summary["counts"]["in_service_length_m"] == 80.0
    assert summary["pipes_by_material"] == [{"material": "clay", "pipes": 1, "length_m": 80.0}]
    assert summary["condition"]["poor_condition_pipes"] == 1
    assert summary["overflows"]["open_events"] == 1
    assert summary["overflows"]["total_volume_m3"] == 25.0


def test_audit_trail_filters(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect")
    rows = reports.list_audit(store, entity="work_order")
    assert len(rows) == 1
    assert rows[0]["entity_code"] == "WO1"
    assert reports.list_audit(store, actor="nobody") == []
    assert len(reports.list_audit(store, entity_code="NORTH")) == 1


def test_digest_surfaces_new_attention_items(store: Store, plant: dict[str, object]) -> None:
    compliance.create_permit(store, ACTOR, "PER1", "NORTH", "Discharge", "2026-01-01", "2026-03-01")
    people.create_operator(store, ACTOR, "OP1", "Olive Operator", "operator")
    certifications.create_certification(
        store, ACTOR, "CERT1", "OP1", "confined_space", "2025-01-01", "2026-02-01", "City"
    )
    sampling.create_schedule(store, ACTOR, "SCH1", "NORTH", "effluent", "bod5", 7, "2026-01-01")
    digest = reports.operations_digest(store, as_of="2026-01-15")
    assert [row["code"] for row in digest["permits_expiring_without_renewal"]] == ["PER1"]
    assert [row["code"] for row in digest["certifications_expiring_within_90_days"]] == ["CERT1"]
    assert [row["code"] for row in digest["sampling_schedules_due"]] == ["SCH1"]
    assert digest["attention_count"] >= 3


def test_digest_new_sections(store: Store, plant: dict[str, object]) -> None:
    alarms.raise_alarm(
        store,
        ACTOR,
        "AL1",
        "NORTH",
        "blower trip",
        severity="critical",
        raised_at="2026-01-10T08:00:00+00:00",
    )
    actions.create_action(store, ACTOR, "CA1", "NORTH", "Fit monitor", due_on="2026-01-12")
    digest = reports.operations_digest(store, as_of="2026-01-15")
    assert [row["code"] for row in digest["escalated_alarms"]] == ["AL1"]
    assert [row["code"] for row in digest["overdue_corrective_actions"]] == ["CA1"]
    assert digest["unacknowledged_handovers"] == []
    assert digest["late_purchase_orders"] == []
    assert digest["customers_with_overdue_invoices"] == []
    assert digest["data_quality_issues"] >= 1
    assert digest["attention_count"] >= 2
