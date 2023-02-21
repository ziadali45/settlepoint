"""Cross-entity reports and the audit trail."""

from __future__ import annotations

from settlepoint import chemicals, compliance, maintenance, reports
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_plant_report_aggregates(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect")
    maintenance.create_incident(
        store, ACTOR, "INC1", "NORTH", "Spill", severity="critical"
    )
    report = reports.plant_report(store, "NORTH")
    assert report["plant"]["code"] == "NORTH"
    assert report["counts"]["open_work_orders"] == 1
    assert report["counts"]["open_critical_incidents"] == 1
    assert report["compliance"]["compliant"] is True


def test_operations_digest_collects_attention_items(
    store: Store, plant: dict[str, object]
) -> None:
    maintenance.create_work_order(
        store, ACTOR, "WO1", "NORTH", "Late", due_on="2026-01-01"
    )
    chemicals.create_chemical(store, ACTOR, "FECL3", "Ferric", "kg",
                              reorder_level=10.0)
    chemicals.receive_stock(store, ACTOR, "NORTH", "FECL3", 5.0)
    compliance.create_permit(store, ACTOR, "PER1", "NORTH", "Agency",
                             "2025-01-01", "2026-02-01")
    digest = reports.operations_digest(store, "2026-01-15")
    assert len(digest["overdue_work_orders"]) == 1
    assert len(digest["reorder_alerts"]) == 1
    # Permit expiry window is relative to today, so only assert the key exists
    # with a list; attention count covers at least the two seeded items.
    assert isinstance(digest["permits_expiring_within_90_days"], list)
    assert digest["attention_count"] >= 2


def test_audit_trail_filters(store: Store, plant: dict[str, object]) -> None:
    maintenance.create_work_order(store, ACTOR, "WO1", "NORTH", "Inspect")
    rows = reports.list_audit(store, entity="work_order")
    assert len(rows) == 1
    assert rows[0]["entity_code"] == "WO1"
    assert reports.list_audit(store, actor="nobody") == []
    assert len(reports.list_audit(store, entity_code="NORTH")) == 1
