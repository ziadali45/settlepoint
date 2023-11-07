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
from settlepoint.cli_support import Handler, Result, negative_if, ok
from settlepoint.errors import invalid
from settlepoint.store import Store


def work_order_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        maintenance.create_work_order(
            store,
            args.actor,
            args.code,
            args.plant,
            args.title,
            asset_code=args.asset,
            priority=args.priority,
            due_on=args.due_on,
            assignee=args.assignee,
        )
    )


def work_order_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(maintenance.list_work_orders(store, args.plant, args.status, args.priority))


def work_order_transition(store: Store, args: argparse.Namespace) -> Result:
    cost = specs.parse_money_cents(args.cost, "cost") if args.cost is not None else None
    return ok(
        maintenance.transition_work_order(
            store, args.actor, args.code, args.status, cost_cents=cost, assignee=args.assignee
        )
    )


def work_order_overdue(store: Store, args: argparse.Namespace) -> Result:
    rows = maintenance.overdue_work_orders(store, args.as_of)
    return negative_if(rows, bool(rows))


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


def work_order_cost(store: Store, args: argparse.Namespace) -> Result:
    result = costing.work_order_cost(store, args.code)
    return negative_if(result, result["over_estimate"] or not result["reconciled"])


def work_order_cost_summary(store: Store, args: argparse.Namespace) -> Result:
    result = costing.plant_cost_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["variance_cents"] > 0 and result["estimate_cents"] > 0)


def asset_cost_history(store: Store, args: argparse.Namespace) -> Result:
    return ok(costing.asset_cost_history(store, args.code))


def incident_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        maintenance.create_incident(
            store,
            args.actor,
            args.code,
            args.plant,
            args.title,
            severity=args.severity,
            description=args.description,
            opened_at=args.opened_at,
        )
    )


def incident_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(maintenance.list_incidents(store, args.plant, args.status))


def incident_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        maintenance.transition_incident(store, args.actor, args.code, args.status, args.resolution)
    )


def operator_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.create_operator(store, args.actor, args.code, args.name, args.licence_level))


def operator_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.list_operators(store, args.active_only))


def operator_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.set_operator_active(store, args.actor, args.code, False))


def operator_activate(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.set_operator_active(store, args.actor, args.code, True))


def certification_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        certifications.create_certification(
            store,
            args.actor,
            args.code,
            args.operator,
            args.kind,
            args.issued_on,
            args.expires_on,
            issuer=args.issuer,
        )
    )


def certification_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(certifications.list_certifications(store, args.operator, args.kind))


def certification_expiring(store: Store, args: argparse.Namespace) -> Result:
    rows = certifications.certifications_expiring(store, args.within_days, as_of=args.as_of)
    return negative_if(rows, bool(rows))


def certification_qualified(store: Store, args: argparse.Namespace) -> Result:
    rows = certifications.qualified_operators(store, args.kind, on_date=args.on_date)
    return negative_if(rows, not rows)


def shift_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        people.create_shift(
            store,
            args.actor,
            args.code,
            args.plant,
            args.operator,
            args.starts_at,
            args.ends_at,
            args.role,
        )
    )


def shift_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(people.list_shifts(store, args.plant, args.operator, args.since, args.until))


def shift_coverage(store: Store, args: argparse.Namespace) -> Result:
    result = people.shift_coverage(store, args.plant, args.on_date)
    return negative_if(result, result["total_shifts"] == 0)


def flow_record(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        billing.record_flow(
            store, args.actor, args.plant, args.date, args.flow_m3, args.rainfall_mm
        )
    )


def flow_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.list_flow(store, args.plant, args.since, args.until))


def flow_summary(store: Store, args: argparse.Namespace) -> Result:
    result = billing.flow_summary(store, args.plant, args.since, args.until)
    return negative_if(result, result["missing_days"] > 0)


def flow_wet_days(store: Store, args: argparse.Namespace) -> Result:
    rows = hydrology.wet_weather_days(
        store, args.plant, args.since, args.until, args.min_rainfall_mm, args.limit
    )
    return negative_if(rows, any(row["overflow_events"] for row in rows))


def customer_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.create_customer(store, args.actor, args.code, args.name))


def customer_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.list_customers(store))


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


def invoice_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.list_invoices(store, args.customer, args.status))


def invoice_show(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.get_invoice(store, args.code))


def invoice_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(billing.transition_invoice(store, args.actor, args.code, args.status))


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


def invoice_payments(store: Store, args: argparse.Namespace) -> Result:
    return ok(payments.list_payments(store, args.invoice, args.customer))


def customer_statement(store: Store, args: argparse.Namespace) -> Result:
    result = payments.customer_statement(store, args.customer)
    return negative_if(result, result["outstanding_cents"] > 0)


def invoice_aging(store: Store, args: argparse.Namespace) -> Result:
    result = payments.aging_report(store, args.as_of)
    return negative_if(result, result["overdue_cents"] > 0)


def collection_follow_up(store: Store, args: argparse.Namespace) -> Result:
    rows = payments.collection_follow_up(store, args.as_of)
    return negative_if(rows, bool(rows))


def handover_create(store: Store, args: argparse.Namespace) -> Result:
    result = handover.create_handover(
        store,
        args.actor,
        args.code,
        args.plant,
        args.shift_on,
        args.outgoing,
        shift_name=args.shift_name,
        incoming=args.incoming,
        summary=args.summary,
        open_issues=args.open_issues,
    )
    return negative_if(result, result["snapshot"]["active_alarms"] > 0)


def handover_list(store: Store, args: argparse.Namespace) -> Result:
    rows = handover.list_handovers(store, args.plant, args.status)
    return negative_if(rows, any(row["status"] == "open" for row in rows))


def handover_acknowledge(store: Store, args: argparse.Namespace) -> Result:
    return ok(handover.acknowledge_handover(store, args.actor, args.code, args.incoming))


def handover_digest(store: Store, args: argparse.Namespace) -> Result:
    result = handover.handover_digest(store, args.plant)
    return negative_if(result, result["unacknowledged"] > 0)


def action_create(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        actions.create_action(
            store,
            args.actor,
            args.code,
            args.plant,
            args.title,
            owner=args.owner,
            due_on=args.due_on,
            incident_code=args.incident,
        )
    )


def action_list(store: Store, args: argparse.Namespace) -> Result:
    rows = actions.list_actions(store, args.plant, args.status, args.owner)
    return negative_if(rows, any(row["status"] in ("open", "in_progress") for row in rows))


def action_transition(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        actions.transition_action(
            store, args.actor, args.code, args.status, evidence=args.evidence, on_date=args.on_date
        )
    )


def action_summary(store: Store, args: argparse.Namespace) -> Result:
    result = actions.action_summary(store, args.plant, args.as_of)
    return negative_if(result, result["overdue"] > 0)


def entry_issue(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        confined.issue_permit(
            store,
            args.actor,
            args.code,
            args.plant,
            args.location,
            args.work,
            args.entrants,
            args.attendant,
            args.rescue_plan,
            args.oxygen_pct,
            args.h2s_ppm,
            args.lel_pct,
            args.valid_from,
            args.valid_until,
        )
    )


def entry_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(confined.list_permits(store, args.plant, args.status))


def entry_close(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        confined.close_permit(
            store,
            args.actor,
            args.code,
            closed_at=args.at,
            note=args.note,
            cancelled=args.cancelled,
        )
    )


def entry_board(store: Store, args: argparse.Namespace) -> Result:
    result = confined.permit_board(store, args.plant, args.at)
    return negative_if(result, bool(result["expired_unclosed"]))


def legionella_outlet_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        legionella.create_outlet(
            store,
            args.actor,
            args.code,
            args.plant,
            args.location,
            args.kind,
            flush_interval_days=args.flush_interval_days,
        )
    )


def legionella_outlets(store: Store, args: argparse.Namespace) -> Result:
    return ok(legionella.list_outlets(store, args.plant, args.status))


def legionella_flush(store: Store, args: argparse.Namespace) -> Result:
    result = legionella.record_flush(
        store,
        args.actor,
        args.code,
        args.outlet,
        args.on_date,
        temperature_c=args.temperature_c,
        flushed_by=args.flushed_by,
    )
    return negative_if(result, result["temperature_verdict"] == "growth_range")


def legionella_summary(store: Store, args: argparse.Namespace) -> Result:
    result = legionella.legionella_summary(store, args.plant, args.as_of)
    return negative_if(
        result, result["partial"] or bool(result["overdue"] or result["growth_range"])
    )


def lifting_add(store: Store, args: argparse.Namespace) -> Result:
    return ok(
        lifting.create_equipment(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.kind,
            args.swl_kg,
            lifts_people=args.lifts_people,
        )
    )


def lifting_list(store: Store, args: argparse.Namespace) -> Result:
    return ok(lifting.list_equipment(store, args.plant, args.status))


def lifting_examine(store: Store, args: argparse.Namespace) -> Result:
    result = lifting.record_examination(
        store,
        args.actor,
        args.code,
        args.equipment,
        args.on_date,
        args.examiner,
        args.result,
        defects=args.defects,
    )
    return negative_if(result, result["result"] == "fail")


def lifting_summary(store: Store, args: argparse.Namespace) -> Result:
    result = lifting.lifting_summary(store, args.plant, args.as_of)
    return negative_if(result, result["partial"] or bool(result["unfit"]))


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
    "work_order_add": work_order_add,
    "work_order_list": work_order_list,
    "work_order_transition": work_order_transition,
    "work_order_overdue": work_order_overdue,
    "work_order_estimate": work_order_estimate,
    "work_order_labour_add": work_order_labour_add,
    "work_order_part_add": work_order_part_add,
    "work_order_cost": work_order_cost,
    "work_order_cost_summary": work_order_cost_summary,
    "asset_cost_history": asset_cost_history,
    "incident_add": incident_add,
    "incident_list": incident_list,
    "incident_transition": incident_transition,
    "operator_add": operator_add,
    "operator_list": operator_list,
    "operator_deactivate": operator_deactivate,
    "operator_activate": operator_activate,
    "certification_add": certification_add,
    "certification_list": certification_list,
    "certification_expiring": certification_expiring,
    "certification_qualified": certification_qualified,
    "shift_add": shift_add,
    "shift_list": shift_list,
    "shift_coverage": shift_coverage,
    "flow_record": flow_record,
    "flow_list": flow_list,
    "flow_summary": flow_summary,
    "flow_wet_days": flow_wet_days,
    "customer_add": customer_add,
    "customer_list": customer_list,
    "invoice_create": invoice_create,
    "invoice_list": invoice_list,
    "invoice_show": invoice_show,
    "invoice_transition": invoice_transition,
    "invoice_pay": invoice_pay,
    "invoice_payments": invoice_payments,
    "customer_statement": customer_statement,
    "invoice_aging": invoice_aging,
    "collection_follow_up": collection_follow_up,
    "handover_create": handover_create,
    "handover_list": handover_list,
    "handover_acknowledge": handover_acknowledge,
    "handover_digest": handover_digest,
    "action_create": action_create,
    "action_list": action_list,
    "action_transition": action_transition,
    "action_summary": action_summary,
    "entry_issue": entry_issue,
    "entry_list": entry_list,
    "entry_close": entry_close,
    "entry_board": entry_board,
    "legionella_outlet_add": legionella_outlet_add,
    "legionella_outlets": legionella_outlets,
    "legionella_flush": legionella_flush,
    "legionella_summary": legionella_summary,
    "lifting_add": lifting_add,
    "lifting_list": lifting_list,
    "lifting_examine": lifting_examine,
    "lifting_summary": lifting_summary,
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
