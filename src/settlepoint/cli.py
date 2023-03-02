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
from collections.abc import Sequence
from typing import Any

from settlepoint import specs, transfer
from settlepoint.cli_handlers_admin import ADMIN_HANDLERS
from settlepoint.cli_handlers_ops import OPERATIONS_HANDLERS
from settlepoint.cli_render import render_text
from settlepoint.cli_support import Handler, ok
from settlepoint.errors import DomainError
from settlepoint.store import Store

HANDLERS: dict[str, Handler] = {**OPERATIONS_HANDLERS, **ADMIN_HANDLERS}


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


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = HANDLERS.get(str(args.handler))
    if handler is None:  # pragma: no cover - parser only sets known handlers
        parser.error(f"unknown command {args.handler}")
    try:
        if args.handler == "restore":
            # Close nothing: restore replaces the --db file, so do not open it.
            payload, code = ok(transfer.restore_database(args.path, args.db))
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
