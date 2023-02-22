"""Thin command-line interface: parse, call the domain, format.

Exit-code contract: 0 answered, 1 negative/partial answer (permit
violations, reorder alerts, overdue work, partial import), 2 unusable
input or environment. JSON mode always emits one JSON document.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from typing import Any

from settlepoint import (
    __version__,
    assets,
    billing,
    chemicals,
    compliance,
    maintenance,
    people,
    plants,
    reports,
    specs,
    transfer,
)
from settlepoint.errors import DomainError, invalid
from settlepoint.store import Store

Result = tuple[Any, int]
Handler = Callable[[Store, argparse.Namespace], Result]


def _ok(payload: Any) -> Result:
    return payload, 0


def _negative_if(payload: Any, condition: bool) -> Result:
    return payload, 1 if condition else 0


# --- handlers ---------------------------------------------------------------


def _init(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        {"database": str(store.path), "integrity": store.integrity_check(), "version": __version__}
    )


def _version(store: Store, args: argparse.Namespace) -> Result:
    return _ok({"version": __version__})


def _plant_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.create_plant(store, args.actor, args.code, args.name, args.design_flow_m3d))


def _plant_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.list_plants(store, args.status))


def _plant_show(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.get_plant(store, args.code))


def _plant_status(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.set_plant_status(store, args.actor, args.code, args.status))


def _plant_capacity(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.plant_capacity(store, args.code))


def _unit_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        plants.create_unit(
            store, args.actor, args.code, args.plant, args.name, args.kind, args.capacity_m3d
        )
    )


def _unit_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.list_units(store, args.plant, args.status))


def _unit_status(store: Store, args: argparse.Namespace) -> Result:
    return _ok(plants.set_unit_status(store, args.actor, args.code, args.status))


def _asset_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        assets.create_asset(
            store,
            args.actor,
            args.code,
            args.plant,
            args.name,
            args.kind,
            unit_code=args.unit,
            criticality=args.criticality,
            installed_on=args.installed_on,
            next_service_on=args.next_service_on,
        )
    )


def _asset_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(assets.list_assets(store, args.plant, args.status, args.criticality))


def _asset_show(store: Store, args: argparse.Namespace) -> Result:
    return _ok(assets.get_asset(store, args.code))


def _asset_status(store: Store, args: argparse.Namespace) -> Result:
    return _ok(assets.set_asset_status(store, args.actor, args.code, args.status))


def _asset_service(store: Store, args: argparse.Namespace) -> Result:
    return _ok(assets.record_service(store, args.actor, args.code, args.next_service_on))


def _asset_service_due(store: Store, args: argparse.Namespace) -> Result:
    rows = assets.service_due(store, args.as_of)
    return _negative_if(rows, bool(rows))


def _permit_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        compliance.create_permit(
            store,
            args.actor,
            args.code,
            args.plant,
            args.authority,
            args.issued_on,
            args.expires_on,
        )
    )


def _permit_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(compliance.list_permits(store, args.plant, args.status))


def _permit_status(store: Store, args: argparse.Namespace) -> Result:
    return _ok(compliance.set_permit_status(store, args.actor, args.code, args.status))


def _permit_limit_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        compliance.add_permit_limit(
            store,
            args.actor,
            args.permit,
            args.parameter,
            args.limit_value,
            args.unit,
            args.averaging,
        )
    )


def _permit_limits(store: Store, args: argparse.Namespace) -> Result:
    return _ok(compliance.list_permit_limits(store, args.permit))


def _sample_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        compliance.create_sample(
            store,
            args.actor,
            args.code,
            args.plant,
            args.point,
            args.sampled_at,
            args.sampler,
            unit_code=args.unit,
        )
    )


def _sample_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(compliance.list_samples(store, args.plant, args.point, args.limit))


def _result_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        compliance.add_result(
            store, args.actor, args.sample, args.parameter, args.value, args.unit, args.method
        )
    )


def _result_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(compliance.list_results(store, args.sample))


def _compliance_check(store: Store, args: argparse.Namespace) -> Result:
    result = compliance.compliance_check(store, args.plant, since=args.since, until=args.until)
    return _negative_if(result, not bool(result["compliant"]))


def _removal(store: Store, args: argparse.Namespace) -> Result:
    result = compliance.removal_efficiency(store, args.plant, args.parameter, on_date=args.on_date)
    return _negative_if(result, result["removal_pct"] is None)


def _chemical_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        chemicals.create_chemical(
            store,
            args.actor,
            args.code,
            args.name,
            args.unit,
            reorder_level=args.reorder_level,
            unit_cost_cents=specs.parse_money_cents(args.unit_cost, "unit_cost"),
        )
    )


def _chemical_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(chemicals.list_chemicals(store))


def _stock_receive(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        chemicals.receive_stock(
            store, args.actor, args.plant, args.chemical, args.quantity, args.note
        )
    )


def _stock_dose(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        chemicals.dose_chemical(
            store, args.actor, args.plant, args.chemical, args.quantity, args.note
        )
    )


def _stock_adjust(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        chemicals.adjust_stock(
            store, args.actor, args.plant, args.chemical, args.delta, args.reason, args.note
        )
    )


def _stock_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(chemicals.list_stock(store, args.plant))


def _stock_reorder(store: Store, args: argparse.Namespace) -> Result:
    rows = chemicals.reorder_alerts(store, args.plant)
    return _negative_if(rows, bool(rows))


def _stock_movements(store: Store, args: argparse.Namespace) -> Result:
    return _ok(chemicals.list_movements(store, args.plant, args.limit))


def _work_order_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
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


def _work_order_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(maintenance.list_work_orders(store, args.plant, args.status, args.priority))


def _work_order_transition(store: Store, args: argparse.Namespace) -> Result:
    cost = specs.parse_money_cents(args.cost, "cost") if args.cost is not None else None
    return _ok(
        maintenance.transition_work_order(
            store, args.actor, args.code, args.status, cost_cents=cost, assignee=args.assignee
        )
    )


def _work_order_overdue(store: Store, args: argparse.Namespace) -> Result:
    rows = maintenance.overdue_work_orders(store, args.as_of)
    return _negative_if(rows, bool(rows))


def _incident_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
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


def _incident_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(maintenance.list_incidents(store, args.plant, args.status))


def _incident_transition(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        maintenance.transition_incident(store, args.actor, args.code, args.status, args.resolution)
    )


def _operator_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(people.create_operator(store, args.actor, args.code, args.name, args.licence_level))


def _operator_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(people.list_operators(store, args.active_only))


def _operator_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return _ok(people.set_operator_active(store, args.actor, args.code, False))


def _operator_activate(store: Store, args: argparse.Namespace) -> Result:
    return _ok(people.set_operator_active(store, args.actor, args.code, True))


def _shift_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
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


def _shift_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(people.list_shifts(store, args.plant, args.operator, args.since, args.until))


def _shift_coverage(store: Store, args: argparse.Namespace) -> Result:
    result = people.shift_coverage(store, args.plant, args.on_date)
    return _negative_if(result, result["total_shifts"] == 0)


def _flow_record(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        billing.record_flow(
            store, args.actor, args.plant, args.date, args.flow_m3, args.rainfall_mm
        )
    )


def _flow_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.list_flow(store, args.plant, args.since, args.until))


def _flow_summary(store: Store, args: argparse.Namespace) -> Result:
    result = billing.flow_summary(store, args.plant, args.since, args.until)
    return _negative_if(result, result["missing_days"] > 0)


def _customer_add(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.create_customer(store, args.actor, args.code, args.name))


def _customer_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.list_customers(store))


def _parse_invoice_line(raw: str) -> tuple[str, float, int]:
    parts = [part.strip() for part in raw.split("|")]
    if len(parts) != 3:
        raise invalid("line", "expected 'description|quantity|unit-price'")
    try:
        quantity = float(parts[1])
    except ValueError:
        raise invalid("line", "quantity must be a number") from None
    return parts[0], quantity, specs.parse_money_cents(parts[2], "line unit price")


def _invoice_create(store: Store, args: argparse.Namespace) -> Result:
    lines = [_parse_invoice_line(raw) for raw in args.line]
    return _ok(
        billing.create_invoice(
            store, args.actor, args.code, args.customer, args.period_start, args.period_end, lines
        )
    )


def _invoice_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.list_invoices(store, args.customer, args.status))


def _invoice_show(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.get_invoice(store, args.code))


def _invoice_transition(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.transition_invoice(store, args.actor, args.code, args.status))


def _report_plant(store: Store, args: argparse.Namespace) -> Result:
    return _ok(reports.plant_report(store, args.plant))


def _report_digest(store: Store, args: argparse.Namespace) -> Result:
    result = reports.operations_digest(store, args.as_of)
    return _negative_if(result, result["attention_count"] > 0)


def _report_revenue(store: Store, args: argparse.Namespace) -> Result:
    return _ok(billing.revenue_summary(store))


def _audit_list(store: Store, args: argparse.Namespace) -> Result:
    return _ok(
        reports.list_audit(store, args.entity, args.entity_code, args.filter_actor, args.limit)
    )


def _export(store: Store, args: argparse.Namespace) -> Result:
    return _ok(transfer.write_export(store, args.path))


def _import(store: Store, args: argparse.Namespace) -> Result:
    result = transfer.read_import(store, args.actor, args.path)
    return _negative_if(result, bool(result["partial"]))


def _backup(store: Store, args: argparse.Namespace) -> Result:
    return _ok(transfer.backup_database(store, args.path))


def _restore(store: Store, args: argparse.Namespace) -> Result:
    # Restore writes the --db path; the open handle is closed by main first
    # via a dedicated flag handled there. Here we only validate the source.
    return _ok(transfer.restore_database(args.path, store.path))


HANDLERS: dict[str, Handler] = {
    name[1:]: obj
    for name, obj in list(globals().items())
    if name.startswith("_")
    and callable(obj)
    and name not in {"_ok", "_negative_if", "_parse_invoice_line"}
}


# --- parser -----------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="settlepoint",
        description="Wastewater treatment plant and sewer network operations",
    )
    parser.add_argument("--db", default="settlepoint.db", help="database path")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    parser.add_argument("--actor", default=None, help="who is making a change")
    sub = parser.add_subparsers(dest="command", required=True)

    def leaf(
        parent: argparse._SubParsersAction[Any], name: str, handler: str, help_text: str
    ) -> argparse.ArgumentParser:
        cmd: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
        cmd.set_defaults(handler=handler)
        return cmd

    def group(name: str, help_text: str) -> argparse._SubParsersAction[Any]:
        cmd = sub.add_parser(name, help=help_text)
        return cmd.add_subparsers(dest=f"{name}_command", required=True)

    leaf(sub, "init", "init", "create or verify the database")
    leaf(sub, "version", "version", "print the version")

    g = group("plant", "treatment plants")
    cmd = leaf(g, "add", "plant_add", "add a plant")
    cmd.add_argument("code")
    cmd.add_argument("name")
    cmd.add_argument("--design-flow-m3d", type=float, required=True)
    cmd = leaf(g, "list", "plant_list", "list plants")
    cmd.add_argument("--status")
    cmd = leaf(g, "show", "plant_show", "show a plant")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "plant_status", "change plant status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.PLANT_STATUSES)
    cmd = leaf(g, "capacity", "plant_capacity", "capacity and bottleneck")
    cmd.add_argument("code")

    g = group("unit", "process units")
    cmd = leaf(g, "add", "unit_add", "add a process unit")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.UNIT_KINDS)
    cmd.add_argument("--capacity-m3d", type=float, required=True)
    cmd = leaf(g, "list", "unit_list", "list process units")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.UNIT_STATUSES)
    cmd = leaf(g, "status", "unit_status", "change unit status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.UNIT_STATUSES)

    g = group("asset", "equipment assets")
    cmd = leaf(g, "add", "asset_add", "add an asset")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.ASSET_KINDS)
    cmd.add_argument("--unit")
    cmd.add_argument("--criticality", default="medium", choices=specs.CRITICALITIES)
    cmd.add_argument("--installed-on")
    cmd.add_argument("--next-service-on")
    cmd = leaf(g, "list", "asset_list", "list assets")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.ASSET_STATUSES)
    cmd.add_argument("--criticality", choices=specs.CRITICALITIES)
    cmd = leaf(g, "show", "asset_show", "show an asset")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "asset_status", "change asset status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.ASSET_STATUSES)
    cmd = leaf(g, "service", "asset_service", "record a service")
    cmd.add_argument("code")
    cmd.add_argument("--next-service-on", required=True)
    cmd = leaf(g, "service-due", "asset_service_due", "assets due for service")
    cmd.add_argument("--as-of")

    g = group("permit", "discharge permits")
    cmd = leaf(g, "add", "permit_add", "add a permit")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--authority", required=True)
    cmd.add_argument("--issued-on", required=True)
    cmd.add_argument("--expires-on", required=True)
    cmd = leaf(g, "list", "permit_list", "list permits")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.PERMIT_STATUSES)
    cmd = leaf(g, "status", "permit_status", "change permit status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.PERMIT_STATUSES)
    cmd = leaf(g, "limit-add", "permit_limit_add", "add a permit limit")
    cmd.add_argument("permit")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("limit_value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--averaging", default="daily", choices=specs.AVERAGING_PERIODS)
    cmd = leaf(g, "limits", "permit_limits", "list permit limits")
    cmd.add_argument("permit")

    g = group("sample", "samples and lab results")
    cmd = leaf(g, "add", "sample_add", "record a sample")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--sampled-at", required=True)
    cmd.add_argument("--sampler", required=True)
    cmd.add_argument("--unit")
    cmd = leaf(g, "list", "sample_list", "list samples")
    cmd.add_argument("--plant")
    cmd.add_argument("--point", choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--limit", type=int, default=100)
    cmd = leaf(g, "result-add", "result_add", "add a lab result")
    cmd.add_argument("sample")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--method", default="")
    cmd = leaf(g, "results", "result_list", "list lab results")
    cmd.add_argument("sample")

    cmd = leaf(sub, "compliance", "compliance_check", "check permit compliance")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(sub, "removal", "removal", "removal efficiency")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--on-date")

    g = group("chemical", "treatment chemicals")
    cmd = leaf(g, "add", "chemical_add", "add a chemical")
    cmd.add_argument("code")
    cmd.add_argument("name")
    cmd.add_argument("--unit", required=True)
    cmd.add_argument("--reorder-level", type=float, default=0.0)
    cmd.add_argument("--unit-cost", default="0")
    leaf(g, "list", "chemical_list", "list chemicals")

    g = group("stock", "chemical stock")
    for name, handler, help_text in (
        ("receive", "stock_receive", "receive a delivery"),
        ("dose", "stock_dose", "dose from stock"),
    ):
        cmd = leaf(g, name, handler, help_text)
        cmd.add_argument("--plant", required=True)
        cmd.add_argument("--chemical", required=True)
        cmd.add_argument("quantity", type=float)
        cmd.add_argument("--note", default="")
    cmd = leaf(g, "adjust", "stock_adjust", "adjust stock by a signed delta")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("delta", type=float)
    cmd.add_argument("--reason", required=True, choices=specs.MOVEMENT_REASONS)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "list", "stock_list", "list stock levels")
    cmd.add_argument("--plant")
    cmd = leaf(g, "reorder", "stock_reorder", "stock at or below reorder level")
    cmd.add_argument("--plant")
    cmd = leaf(g, "movements", "stock_movements", "stock movement history")
    cmd.add_argument("--plant")
    cmd.add_argument("--limit", type=int, default=100)

    g = group("work-order", "maintenance work orders")
    cmd = leaf(g, "add", "work_order_add", "raise a work order")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("title")
    cmd.add_argument("--asset")
    cmd.add_argument("--priority", default="normal", choices=specs.WORK_ORDER_PRIORITIES)
    cmd.add_argument("--due-on")
    cmd.add_argument("--assignee", default="")
    cmd = leaf(g, "list", "work_order_list", "list work orders")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.WORK_ORDER_STATUSES)
    cmd.add_argument("--priority", choices=specs.WORK_ORDER_PRIORITIES)
    cmd = leaf(g, "transition", "work_order_transition", "move a work order")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.WORK_ORDER_STATUSES)
    cmd.add_argument("--cost")
    cmd.add_argument("--assignee")
    cmd = leaf(g, "overdue", "work_order_overdue", "overdue work orders")
    cmd.add_argument("--as-of")

    g = group("incident", "operational incidents")
    cmd = leaf(g, "add", "incident_add", "open an incident")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("title")
    cmd.add_argument("--severity", default="minor", choices=specs.INCIDENT_SEVERITIES)
    cmd.add_argument("--description", default="")
    cmd.add_argument("--opened-at")
    cmd = leaf(g, "list", "incident_list", "list incidents")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.INCIDENT_STATUSES)
    cmd = leaf(g, "transition", "incident_transition", "move an incident")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.INCIDENT_STATUSES)
    cmd.add_argument("--resolution", default="")

    g = group("operator", "operators")
    cmd = leaf(g, "add", "operator_add", "add an operator")
    cmd.add_argument("code")
    cmd.add_argument("name")
    cmd.add_argument("--licence-level", default="operator", choices=specs.LICENCE_LEVELS)
    cmd = leaf(g, "list", "operator_list", "list operators")
    cmd.add_argument("--active-only", action="store_true")
    cmd = leaf(g, "deactivate", "operator_deactivate", "deactivate an operator")
    cmd.add_argument("code")
    cmd = leaf(g, "activate", "operator_activate", "activate an operator")
    cmd.add_argument("code")

    g = group("shift", "operator shifts")
    cmd = leaf(g, "add", "shift_add", "roster a shift")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--operator", required=True)
    cmd.add_argument("--starts-at", required=True)
    cmd.add_argument("--ends-at", required=True)
    cmd.add_argument("--role", default="operator", choices=specs.SHIFT_ROLES)
    cmd = leaf(g, "list", "shift_list", "list shifts")
    cmd.add_argument("--plant")
    cmd.add_argument("--operator")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "coverage", "shift_coverage", "shift coverage for a day")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--on-date", required=True)

    g = group("flow", "flow readings")
    cmd = leaf(g, "record", "flow_record", "record a daily flow")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("date")
    cmd.add_argument("flow_m3", type=float)
    cmd.add_argument("--rainfall-mm", type=float, default=0.0)
    cmd = leaf(g, "list", "flow_list", "list flow readings")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "flow_summary", "summarise flow over a period")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)

    g = group("customer", "billing customers")
    cmd = leaf(g, "add", "customer_add", "add a customer")
    cmd.add_argument("code")
    cmd.add_argument("name")
    leaf(g, "list", "customer_list", "list customers")

    g = group("invoice", "invoices")
    cmd = leaf(g, "create", "invoice_create", "create an invoice")
    cmd.add_argument("code")
    cmd.add_argument("--customer", required=True)
    cmd.add_argument("--period-start", required=True)
    cmd.add_argument("--period-end", required=True)
    cmd.add_argument(
        "--line",
        action="append",
        required=True,
        help="'description|quantity|unit-price', repeatable",
    )
    cmd = leaf(g, "list", "invoice_list", "list invoices")
    cmd.add_argument("--customer")
    cmd.add_argument("--status", choices=specs.INVOICE_STATUSES)
    cmd = leaf(g, "show", "invoice_show", "show an invoice")
    cmd.add_argument("code")
    cmd = leaf(g, "transition", "invoice_transition", "move an invoice")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.INVOICE_STATUSES)

    g = group("report", "operational reports")
    cmd = leaf(g, "plant", "report_plant", "plant report")
    cmd.add_argument("--plant", required=True)
    cmd = leaf(g, "digest", "report_digest", "operations digest")
    cmd.add_argument("--as-of")
    leaf(g, "revenue", "report_revenue", "revenue summary")

    cmd = leaf(sub, "audit", "audit_list", "audit trail")
    cmd.add_argument("--entity")
    cmd.add_argument("--entity-code")
    cmd.add_argument("--filter-actor")
    cmd.add_argument("--limit", type=int, default=100)

    cmd = leaf(sub, "export", "export", "export JSON bundle")
    cmd.add_argument("path")
    cmd = leaf(sub, "import", "import", "import JSON bundle")
    cmd.add_argument("path")
    cmd = leaf(sub, "backup", "backup", "back up the database")
    cmd.add_argument("path")
    cmd = leaf(sub, "restore", "restore", "restore the database from a backup")
    cmd.add_argument("path")
    return parser


def leaf_commands(parser: argparse.ArgumentParser) -> list[str]:
    """All leaf command paths, e.g. 'plant add' — used by docs tests."""
    found: list[str] = []

    def walk(current: argparse.ArgumentParser, prefix: str) -> None:
        for action in current._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub_parser in action.choices.items():
                    path = f"{prefix} {name}".strip()
                    if sub_parser.get_default("handler"):
                        found.append(path)
                    walk(sub_parser, path)

    walk(parser, "")
    return sorted(found)


def render_text(payload: Any, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(payload, dict):
        if not payload:
            return f"{pad}(empty)"
        lines = []
        for key, value in payload.items():
            if isinstance(value, (dict, list)) and value:
                lines.append(f"{pad}{key}:")
                lines.append(render_text(value, indent + 1))
            elif isinstance(value, list):
                lines.append(f"{pad}{key}: (none)")
            else:
                lines.append(f"{pad}{key}: {value}")
        return "\n".join(lines)
    if isinstance(payload, list):
        if not payload:
            return f"{pad}(none)"
        return "\n".join(render_text(item, indent) for item in payload)
    return f"{pad}{payload}"


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS.get(str(args.handler))
    if handler is None:  # pragma: no cover - parser only sets known handlers
        parser.error(f"unknown command {args.handler}")
    try:
        if args.handler == "restore":
            # Close nothing: restore replaces the --db file, so do not open it.
            payload, code = _ok(transfer.restore_database(args.path, args.db))
        else:
            with Store(args.db) as store:
                payload, code = handler(store, args)
    except DomainError as exc:
        if args.json:
            print(json.dumps(exc.to_dict(), indent=2, sort_keys=True))
        else:
            print(f"error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 2
    except (sqlite3.Error, OSError) as exc:
        if args.json:
            print(
                json.dumps({"error": "environment", "message": str(exc)}, indent=2, sort_keys=True)
            )
        else:
            print(f"error [environment]: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
    else:
        print(render_text(payload))
    return code


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
