"""Cross-entity operational reports and audit-trail queries."""

from __future__ import annotations

from typing import Any

from settlepoint import actions, alarms, data_quality, handover, payments, purchasing, specs
from settlepoint.assets import asset_health, service_due
from settlepoint.billing import revenue_summary
from settlepoint.certifications import certifications_expiring
from settlepoint.chemicals import reorder_alerts
from settlepoint.compliance_samples import compliance_check
from settlepoint.errors import invalid
from settlepoint.maintenance import maintenance_backlog, overdue_work_orders
from settlepoint.network_events import condition_summary, inspections_due
from settlepoint.network_overflows import overflow_summary
from settlepoint.plants import get_plant, plant_capacity
from settlepoint.renewals import permits_expiring
from settlepoint.sampling import schedules_due
from settlepoint.store import Store


def plant_report(store: Store, plant_code: str) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    code = str(plant["code"])
    counts = store.query_one_required(
        "SELECT"
        " (SELECT COUNT(*) FROM process_units WHERE plant_code = ?) AS units,"
        " (SELECT COUNT(*) FROM assets WHERE plant_code = ?) AS assets,"
        " (SELECT COUNT(*) FROM permits WHERE plant_code = ? AND status = 'active')"
        "   AS active_permits,"
        " (SELECT COUNT(*) FROM samples WHERE plant_code = ?) AS samples,"
        " (SELECT COUNT(*) FROM work_orders WHERE plant_code = ?"
        "   AND status IN ('open', 'in_progress', 'on_hold')) AS open_work_orders,"
        " (SELECT COUNT(*) FROM incidents WHERE plant_code = ? AND status != 'closed')"
        "   AS open_incidents,"
        " (SELECT COUNT(*) FROM incidents WHERE plant_code = ?"
        "   AND status != 'closed' AND severity = 'critical') AS open_critical_incidents",
        (code, code, code, code, code, code, code),
    )
    compliance = compliance_check(store, code)
    return {
        "plant": plant,
        "counts": counts,
        "capacity": plant_capacity(store, code),
        "asset_health": asset_health(store, code),
        "maintenance": maintenance_backlog(store, code),
        "compliance": {
            "assessed": compliance["assessed"],
            "violation_count": compliance["violation_count"],
            "unassessed_count": compliance["unassessed_count"],
            "compliant": compliance["compliant"],
        },
        "reorder_alerts": reorder_alerts(store, code),
    }


def operations_digest(store: Store, as_of: str | None = None) -> dict[str, Any]:
    """Everything needing attention today, across all plants."""
    overdue = overdue_work_orders(store, as_of)
    due_assets = service_due(store, as_of)
    alerts = reorder_alerts(store)
    critical = store.query_all(
        "SELECT * FROM incidents WHERE status != 'closed' AND severity = 'critical'"
        " ORDER BY opened_at, code"
    )
    expiring = permits_expiring(store, 90, as_of)
    expiring_no_renewal = [row for row in expiring if not row["open_renewal"]]
    expiring_certs = certifications_expiring(store, 90, as_of)
    due_schedules = schedules_due(store, as_of)
    open_manifests = store.query_all(
        "SELECT * FROM sludge_manifests WHERE status IN ('prepared', 'in_transit')"
        " ORDER BY created_at, code"
    )
    open_overflows = store.query_all(
        "SELECT * FROM overflow_events WHERE status != 'closed' ORDER BY started_at, code"
    )
    blocked_manholes = store.query_all(
        "SELECT * FROM manholes WHERE status = 'blocked' ORDER BY catchment_code, code"
    )
    due_inspections = inspections_due(store, as_of)
    moment = f"{specs.as_of_day(as_of).isoformat()}T23:59:59+00:00"
    escalated_alarms = alarms.alarm_summary(store, as_of=moment)["escalated"]
    action_state = actions.action_summary(store, as_of=as_of)
    overdue_actions = [
        action
        for action in actions.list_actions(store)
        if action["code"] in set(action_state["overdue_codes"])
    ]
    unacknowledged = handover.handover_digest(store)["open_handovers"]
    late_orders = purchasing.late_orders(store, as_of)
    overdue_invoices = payments.collection_follow_up(store, as_of)
    quality = data_quality.data_quality_report(store, as_of=as_of)
    sections: dict[str, list[Any]] = {
        "overdue_work_orders": overdue,
        "service_due_assets": due_assets,
        "reorder_alerts": alerts,
        "open_critical_incidents": critical,
        "permits_expiring_within_90_days": expiring,
        "permits_expiring_without_renewal": expiring_no_renewal,
        "certifications_expiring_within_90_days": expiring_certs,
        "sampling_schedules_due": due_schedules,
        "open_sludge_manifests": open_manifests,
        "open_overflows": open_overflows,
        "blocked_manholes": blocked_manholes,
        "inspections_due": due_inspections,
        "escalated_alarms": escalated_alarms,
        "overdue_corrective_actions": overdue_actions,
        "unacknowledged_handovers": unacknowledged,
        "late_purchase_orders": late_orders,
        "customers_with_overdue_invoices": overdue_invoices,
    }
    return {
        **sections,
        "attention_count": sum(len(rows) for rows in sections.values()),
        "data_quality_score_pct": quality["score_pct"],
        "data_quality_issues": quality["total_issues"],
        "revenue": revenue_summary(store),
    }


def network_summary(store: Store) -> dict[str, Any]:
    """Sewer-network totals across every catchment."""
    counts = store.query_one_required(
        "SELECT"
        " (SELECT COUNT(*) FROM catchments) AS catchments,"
        " (SELECT COUNT(*) FROM manholes) AS manholes,"
        " (SELECT COUNT(*) FROM manholes WHERE status = 'blocked') AS blocked_manholes,"
        " (SELECT COUNT(*) FROM pipe_segments) AS pipe_segments,"
        " (SELECT COALESCE(SUM(length_m), 0) FROM pipe_segments"
        "   WHERE status = 'in_service') AS in_service_length_m,"
        " (SELECT COUNT(*) FROM pipe_segments WHERE status = 'collapsed')"
        "   AS collapsed_pipes"
    )
    by_material = store.query_all(
        "SELECT material, COUNT(*) AS pipes, COALESCE(SUM(length_m), 0) AS length_m"
        " FROM pipe_segments GROUP BY material ORDER BY material"
    )
    return {
        "counts": counts,
        "pipes_by_material": by_material,
        "condition": condition_summary(store),
        "overflows": overflow_summary(store),
        "inspections_due": len(inspections_due(store)),
    }


def list_audit(
    store: Store,
    entity: str | None = None,
    entity_code: str | None = None,
    actor: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    if limit < 1 or limit > 10000:
        raise invalid("limit", "must be between 1 and 10000")
    code = specs.optional_code(entity_code, "entity_code")
    return store.query_all(
        "SELECT * FROM audit_log WHERE (? IS NULL OR entity = ?)"
        " AND (? IS NULL OR entity_code = ?) AND (? IS NULL OR actor = ?)"
        " ORDER BY id DESC LIMIT ?",
        (entity, entity, code, code, actor, actor, limit),
    )
