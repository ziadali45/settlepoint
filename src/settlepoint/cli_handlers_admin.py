"""CLI handlers for administration: work orders, incidents, people,
flow, billing, budgets, reports, audit, and data movement.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    actions,
    billing,
    budget_feed,
    budgets,
    certifications,
    confined,
    costing,
    csv_export,
    fire,
    handover,
    hydrology,
    legionella,
    lifting,
    maintenance,
    noise,
    payments,
    people,
    permissions,
    reports,
    specs,
    transfer,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, negative_if, ok
from settlepoint.errors import invalid
from settlepoint.store import Store


def work_order_transition(store: Store, args: argparse.Namespace) -> Result:
    cost = specs.parse_money_cents(args.cost, "cost") if args.cost is not None else None
    return ok(
        maintenance.transition_work_order(
            store, args.actor, args.code, args.status, cost_cents=cost, assignee=args.assignee
        )
    )


def work_order_estimate(store: Store, args: argparse.Namespace) -> Result:
    amount = specs.parse_money_cents(args.amount, "amount")
    return ok(costing.set_estimate(store, args.actor, args.code, amount))


def work_order_labour_add(store: Store, args: argparse.Namespace) -> Result:
    rate = specs.parse_money_cents(args.rate, "rate")
    return ok(
        costing.add_labour(
            store,
            args.actor,
            args.code,
            args.worked_on,
            args.hours,
            rate,
            operator_code=args.operator,
            note=args.note,
        )
    )


def work_order_part_add(store: Store, args: argparse.Namespace) -> Result:
    unit_cost = specs.parse_money_cents(args.unit_cost, "unit_cost")
    return ok(
        costing.add_part(
            store,
            args.actor,
            args.code,
            args.description,
            args.quantity,
            unit_cost,
            supplier=args.supplier,
        )
    )


def operator_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.set_operator_active(store, args.actor, args.code, False))


def operator_activate(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.set_operator_active(store, args.actor, args.code, True))


def parse_invoice_line(raw: str) -> tuple[str, float, int]:
    parts = [part.strip() for part in raw.split("|")]
    if len(parts) != 3:
        raise invalid("line", "expected 'description|quantity|unit-price'")
    try:
        quantity = float(parts[1])
    except ValueError:
        raise invalid("line", "quantity must be a number") from None
    return parts[0], quantity, specs.parse_money_cents(parts[2], "line unit price")


def invoice_create(store: Store, args: argparse.Namespace) -> Result:
    lines = [parse_invoice_line(raw) for raw in args.line]
    return ok(
        billing.create_invoice(
            store,
            args.actor,
            args.code,
            args.customer,
            args.period_start,
            args.period_end,
            lines,
            due_on=args.due_on,
        )
    )


def invoice_pay(store: Store, args: argparse.Namespace) -> Result:
    amount = specs.parse_money_cents(args.amount, "amount")
    return ok(
        payments.record_payment(
            store,
            args.actor,
            args.code,
            args.invoice,
            args.paid_on,
            amount,
            method=args.method,
            reference=args.reference,
        )
    )


def fire_test(store: Store, args: argparse.Namespace) -> Result:
    result = fire.record_test(
        store,
        args.actor,
        args.code,
        args.call_point,
        args.on_date,
        args.result,
        sounder_ok=not args.sounder_failed,
        note=args.note,
    )
    return negative_if(result, result["result"] == "fail" or not result["sounder_ok"])


def noise_record(store: Store, args: argparse.Namespace) -> Result:
    result = noise.record_reading(
        store,
        args.actor,
        args.code,
        args.plant,
        args.location,
        args.on_date,
        args.period,
        args.laeq_db,
        background_db=args.background_db,
        source=args.source,
    )
    return negative_if(result, result["exceeds"])


def noise_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        noise.list_readings(store, args.plant, args.period, exceedances_only=args.exceedances_only)
    )


def noise_summary(store: Store, args: argparse.Namespace) -> Result:
    result = noise.noise_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["partial"] or bool(result["exceedances"]))


def fire_call_point_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        fire.create_call_point(store, args.actor, args.code, args.plant, args.location, args.zone)
    )


def fire_call_points(store: Store, args: argparse.Namespace) -> Result:
    return ok(fire.list_call_points(store, args.plant, args.status))


def fire_summary(store: Store, args: argparse.Namespace) -> Result:
    result = fire.fire_summary(store, args.plant, args.as_of)
    return negative_if(
        result,
        result["partial"]
        or bool(result["rotation_overdue"] or result["failed"])
        or result["weekly_test_overdue"],
    )


def budget_set(store: Store, args: argparse.Namespace) -> Result:
    amount = specs.parse_money_cents(args.amount, "amount")
    return ok(
        budgets.set_budget(
            store, args.actor, args.code, args.plant, args.category, args.period, amount
        )
    )


def budget_actual(store: Store, args: argparse.Namespace) -> Result:
    amount = specs.parse_money_cents(args.amount, "amount", allow_negative=True)
    return ok(
        budgets.record_actual(
            store,
            args.actor,
            args.code,
            args.plant,
            args.category,
            args.spent_on,
            amount,
            args.description,
        )
    )


def budget_variance(store: Store, args: argparse.Namespace) -> Result:
    result = budgets.variance_report(store, args.plant, args.period)
    return negative_if(
        result, bool(result["overspent_categories"] or result["unbudgeted_categories"])
    )


def budget_derived(store: Store, args: argparse.Namespace) -> Result:
    result = budget_feed.derived_actuals(store, args.plant, args.period)
    return negative_if(result, result["partial"])


def budget_reconcile(store: Store, args: argparse.Namespace) -> Result:
    result = budget_feed.reconcile_actuals(store, args.plant, args.period)
    return negative_if(result, result["total_unrecorded_cents"] != 0 or result["partial"])


def budget_post_derived(store: Store, args: argparse.Namespace) -> Result:
    result = budget_feed.post_derived_actuals(store, args.actor, args.plant, args.period)
    return negative_if(result, result["partial"])


def report_plant(store: Store, args: argparse.Namespace) -> Result:
    return ok(reports.plant_report(store, args.plant))


def report_digest(store: Store, args: argparse.Namespace) -> Result:
    result = reports.operations_digest(store, args.as_of)
    return negative_if(result, result["attention_count"] > 0)


def report_revenue(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.revenue_summary(store))


def report_network(store: Store, args: argparse.Namespace) -> Result:
    result = reports.network_summary(store)
    attention = (
        result["counts"]["blocked_manholes"]
        + result["counts"]["collapsed_pipes"]
        + result["overflows"]["open_events"]
    )
    return negative_if(result, attention > 0)


def _rainfall_query(args: argparse.Namespace) -> hydrology.RainfallQuery:
    return hydrology.RainfallQuery(args.plant, args.since, args.until, args.wet_threshold_mm)


def report_rainfall(store: Store, args: argparse.Namespace) -> Result:
    result = hydrology.rainfall_response(store, _rainfall_query(args))
    return negative_if(result, bool(result["partial"] or result["over_design_days"]))


def report_overflow_rainfall(store: Store, args: argparse.Namespace) -> Result:
    result = hydrology.overflow_rainfall(store, _rainfall_query(args))
    dry = result["by_rainfall_class"]["dry"]["events"]
    unknown = result["by_rainfall_class"]["unknown"]["events"]
    return negative_if(result, bool(dry or unknown))


def role_set(store: Store, args: argparse.Namespace) -> Result:
    return ok(permissions.set_role(store, args.actor, args.target_actor, args.role))


def role_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(permissions.list_roles(store))


def role_remove(store: Store, args: argparse.Namespace) -> Result:
    return ok(permissions.remove_role(store, args.actor, args.target_actor))


def audit_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        reports.list_audit(store, args.entity, args.entity_code, args.filter_actor, args.limit)
    )


def export(store: Store, args: argparse.Namespace) -> Result:
    return ok(transfer.write_export(store, args.path))


def export_csv(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        csv_export.export_csv(
            store,
            args.dataset,
            args.path,
            plant_code=args.plant,
            since=args.since,
            until=args.until,
        )
    )


def import_bundle(store: Store, args: argparse.Namespace) -> Result:
    result = transfer.read_import(store, args.actor, args.path)
    return negative_if(result, bool(result["partial"]))


def backup(store: Store, args: argparse.Namespace) -> Result:
    return ok(transfer.backup_database(store, args.path))


def restore(store: Store, args: argparse.Namespace) -> Result:
    # Restore replaces the --db file, so main handles it without opening
    # the database first. This registry entry exists so every leaf
    # command has exactly one handler; calling it with an open store
    # would overwrite a live database, so it refuses loudly.
    raise invalid("restore", "restore must run without opening the target database")


ADMIN_HANDLERS: dict[str, Handler] = {
    "work_order_add": call(
        maintenance.create_work_order,
        "actor",
        "code",
        "plant",
        "title",
        asset_code="asset",
        priority="priority",
        due_on="due_on",
        assignee="assignee",
    ),
    "work_order_list": call(maintenance.list_work_orders, "plant", "status", "priority"),
    "work_order_transition": work_order_transition,
    "work_order_overdue": call_negative(maintenance.overdue_work_orders, bool, "as_of"),
    "work_order_estimate": work_order_estimate,
    "work_order_labour_add": work_order_labour_add,
    "work_order_part_add": work_order_part_add,
    "work_order_cost": call_negative(
        costing.work_order_cost, lambda r: r["over_estimate"] or not r["reconciled"], "code"
    ),
    "work_order_cost_summary": call_negative(
        costing.plant_cost_summary,
        lambda r: r["variance_cents"] > 0 and r["estimate_cents"] > 0,
        "plant",
        "since",
        "until",
    ),
    "asset_cost_history": call(costing.asset_cost_history, "code"),
    "incident_add": call(
        maintenance.create_incident,
        "actor",
        "code",
        "plant",
        "title",
        severity="severity",
        description="description",
        opened_at="opened_at",
    ),
    "incident_list": call(maintenance.list_incidents, "plant", "status"),
    "incident_transition": call(
        maintenance.transition_incident, "actor", "code", "status", "resolution"
    ),
    "operator_add": call(people.create_operator, "actor", "code", "name", "licence_level"),
    "operator_list": call(people.list_operators, "active_only"),
    "operator_deactivate": operator_deactivate,
    "operator_activate": operator_activate,
    "certification_add": call(
        certifications.create_certification,
        "actor",
        "code",
        "operator",
        "kind",
        "issued_on",
        "expires_on",
        issuer="issuer",
    ),
    "certification_list": call(certifications.list_certifications, "operator", "kind"),
    "certification_expiring": call_negative(
        certifications.certifications_expiring, bool, "within_days", as_of="as_of"
    ),
    "certification_qualified": call_negative(
        certifications.qualified_operators, lambda rows: not rows, "kind", on_date="on_date"
    ),
    "shift_add": call(
        people.create_shift, "actor", "code", "plant", "operator", "starts_at", "ends_at", "role"
    ),
    "shift_list": call(people.list_shifts, "plant", "operator", "since", "until"),
    "shift_coverage": call_negative(
        people.shift_coverage, lambda r: r["total_shifts"] == 0, "plant", "on_date"
    ),
    "flow_record": call(billing.record_flow, "actor", "plant", "date", "flow_m3", "rainfall_mm"),
    "flow_list": call(billing.list_flow, "plant", "since", "until"),
    "flow_summary": call_negative(
        billing.flow_summary, lambda r: r["missing_days"] > 0, "plant", "since", "until"
    ),
    "flow_wet_days": call_negative(
        hydrology.wet_weather_days,
        lambda rows: any(row["overflow_events"] for row in rows),
        "plant",
        "since",
        "until",
        "min_rainfall_mm",
        "limit",
    ),
    "customer_add": call(billing.create_customer, "actor", "code", "name"),
    "customer_list": call(billing.list_customers),
    "invoice_create": invoice_create,
    "invoice_list": call(billing.list_invoices, "customer", "status"),
    "invoice_show": call(billing.get_invoice, "code"),
    "invoice_transition": call(billing.transition_invoice, "actor", "code", "status"),
    "invoice_pay": invoice_pay,
    "invoice_payments": call(payments.list_payments, "invoice", "customer"),
    "customer_statement": call_negative(
        payments.customer_statement, lambda r: r["outstanding_cents"] > 0, "customer"
    ),
    "invoice_aging": call_negative(
        payments.aging_report, lambda r: r["overdue_cents"] > 0, "as_of"
    ),
    "collection_follow_up": call_negative(payments.collection_follow_up, bool, "as_of"),
    "handover_create": call_negative(
        handover.create_handover,
        lambda r: r["snapshot"]["active_alarms"] > 0,
        "actor",
        "code",
        "plant",
        "shift_on",
        "outgoing",
        shift_name="shift_name",
        incoming="incoming",
        summary="summary",
        open_issues="open_issues",
    ),
    "handover_list": call_negative(
        handover.list_handovers,
        lambda rows: any(row["status"] == "open" for row in rows),
        "plant",
        "status",
    ),
    "handover_acknowledge": call(handover.acknowledge_handover, "actor", "code", "incoming"),
    "handover_digest": call_negative(
        handover.handover_digest, lambda r: r["unacknowledged"] > 0, "plant"
    ),
    "action_create": call(
        actions.create_action,
        "actor",
        "code",
        "plant",
        "title",
        owner="owner",
        due_on="due_on",
        incident_code="incident",
    ),
    "action_list": call_negative(
        actions.list_actions,
        lambda rows: any(row["status"] in ("open", "in_progress") for row in rows),
        "plant",
        "status",
        "owner",
    ),
    "action_transition": call(
        actions.transition_action, "actor", "code", "status", evidence="evidence", on_date="on_date"
    ),
    "action_summary": call_negative(
        actions.action_summary, lambda r: r["overdue"] > 0, "plant", "as_of"
    ),
    "entry_issue": call(
        confined.issue_permit,
        "actor",
        "code",
        "plant",
        "location",
        "work",
        "entrants",
        "attendant",
        "rescue_plan",
        "oxygen_pct",
        "h2s_ppm",
        "lel_pct",
        "valid_from",
        "valid_until",
    ),
    "entry_list": call(confined.list_permits, "plant", "status"),
    "entry_close": call(
        confined.close_permit, "actor", "code", closed_at="at", note="note", cancelled="cancelled"
    ),
    "entry_board": call_negative(
        confined.permit_board, lambda r: bool(r["expired_unclosed"]), "plant", "at"
    ),
    "legionella_outlet_add": call(
        legionella.create_outlet,
        "actor",
        "code",
        "plant",
        "location",
        "kind",
        flush_interval_days="flush_interval_days",
    ),
    "legionella_outlets": call(legionella.list_outlets, "plant", "status"),
    "legionella_flush": call_negative(
        legionella.record_flush,
        lambda r: r["temperature_verdict"] == "growth_range",
        "actor",
        "code",
        "outlet",
        "on_date",
        temperature_c="temperature_c",
        flushed_by="flushed_by",
    ),
    "legionella_summary": call_negative(
        legionella.legionella_summary,
        lambda r: r["partial"] or bool(r["overdue"] or r["growth_range"]),
        "plant",
        "as_of",
    ),
    "lifting_add": call(
        lifting.create_equipment,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "swl_kg",
        lifts_people="lifts_people",
    ),
    "lifting_list": call(lifting.list_equipment, "plant", "status"),
    "lifting_examine": call_negative(
        lifting.record_examination,
        lambda r: r["result"] == "fail",
        "actor",
        "code",
        "equipment",
        "on_date",
        "examiner",
        "result",
        defects="defects",
    ),
    "lifting_summary": call_negative(
        lifting.lifting_summary, lambda r: r["partial"] or bool(r["unfit"]), "plant", "as_of"
    ),
    "noise_record": noise_record,
    "noise_list": noise_list,
    "noise_summary": noise_summary,
    "fire_call_point_add": fire_call_point_add,
    "fire_call_points": fire_call_points,
    "fire_test": fire_test,
    "fire_summary": fire_summary,
    "budget_set": budget_set,
    "budget_actual": budget_actual,
    "budget_variance": budget_variance,
    "budget_derived": budget_derived,
    "budget_reconcile": budget_reconcile,
    "budget_post_derived": budget_post_derived,
    "report_plant": report_plant,
    "report_digest": report_digest,
    "report_revenue": report_revenue,
    "report_network": report_network,
    "report_rainfall": report_rainfall,
    "report_overflow_rainfall": report_overflow_rainfall,
    "role_set": role_set,
    "role_list": role_list,
    "role_remove": role_remove,
    "audit_list": audit_list,
    "export": export,
    "export_csv": export_csv,
    "import": import_bundle,
    "backup": backup,
    "restore": restore,
}
