"""Argument definitions for administration commands.

Covers work orders, incidents, operators and shifts, flow recording,
customers and invoices, reports, the audit trail, and bundle/backup
data movement. Each leaf names its handler; enumeration choices are
imported from ``specs``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import csv_export, specs
from settlepoint.cli_parser_billing import (
    register_budget,
    register_customer,
    register_flow,
    register_invoice,
)
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter
from settlepoint.cli_parser_safety import (
    register_entry,
    register_fire,
    register_legionella,
    register_lifting,
    register_noise,
)


def register_admin(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("work-order", "maintenance work orders")
    cmd = code_leaf(leaf, g, "add", "work_order_add", "raise a work order")
    plant_arg(cmd, required=True)
    cmd.add_argument("title")
    cmd.add_argument("--asset")
    cmd.add_argument("--priority", default="normal", choices=specs.WORK_ORDER_PRIORITIES)
    cmd.add_argument("--due-on")
    cmd.add_argument("--assignee", default="")
    cmd = leaf(g, "list", "work_order_list", "list work orders")
    plant_arg(cmd)
    status_filter(cmd, specs.WORK_ORDER_STATUSES)
    cmd.add_argument("--priority", choices=specs.WORK_ORDER_PRIORITIES)
    cmd = code_leaf(leaf, g, "transition", "work_order_transition", "move a work order")
    status_arg(cmd, specs.WORK_ORDER_STATUSES)
    cmd.add_argument("--cost")
    cmd.add_argument("--assignee")
    cmd = leaf(g, "overdue", "work_order_overdue", "overdue work orders")
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "estimate", "work_order_estimate", "set a work order estimate")
    cmd.add_argument("--amount", required=True, help="USD estimate")
    cmd = code_leaf(leaf, g, "labour-add", "work_order_labour_add", "book labour to a work order")
    cmd.add_argument("--worked-on", required=True)
    cmd.add_argument("--hours", type=float, required=True)
    cmd.add_argument("--rate", required=True, help="USD per hour")
    cmd.add_argument("--operator")
    cmd.add_argument("--note", default="")
    cmd = code_leaf(leaf, g, "part-add", "work_order_part_add", "book a part to a work order")
    cmd.add_argument("description")
    cmd.add_argument("--quantity", type=float, default=1.0)
    cmd.add_argument("--unit-cost", required=True, help="USD per unit")
    cmd.add_argument("--supplier", default="")
    code_leaf(leaf, g, "cost", "work_order_cost", "entry-backed work order cost")
    cmd = leaf(g, "cost-summary", "work_order_cost_summary", "plant maintenance spend")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    code_leaf(leaf, g, "asset-cost", "asset_cost_history", "lifetime cost for an asset")

    g = group("incident", "operational incidents")
    cmd = code_leaf(leaf, g, "add", "incident_add", "open an incident")
    plant_arg(cmd, required=True)
    cmd.add_argument("title")
    cmd.add_argument("--severity", default="minor", choices=specs.INCIDENT_SEVERITIES)
    cmd.add_argument("--description", default="")
    cmd.add_argument("--opened-at")
    cmd = leaf(g, "list", "incident_list", "list incidents")
    plant_arg(cmd)
    status_filter(cmd, specs.INCIDENT_STATUSES)
    cmd = code_leaf(leaf, g, "transition", "incident_transition", "move an incident")
    status_arg(cmd, specs.INCIDENT_STATUSES)
    cmd.add_argument("--resolution", default="")

    g = group("operator", "operators")
    cmd = code_leaf(leaf, g, "add", "operator_add", "add an operator")
    cmd.add_argument("name")
    cmd.add_argument("--licence-level", default="operator", choices=specs.LICENCE_LEVELS)
    cmd = leaf(g, "list", "operator_list", "list operators")
    cmd.add_argument("--active-only", action="store_true")
    code_leaf(leaf, g, "deactivate", "operator_deactivate", "deactivate an operator")
    code_leaf(leaf, g, "activate", "operator_activate", "activate an operator")

    g = group("certification", "operator certifications")
    cmd = code_leaf(leaf, g, "add", "certification_add", "record an operator certification")
    cmd.add_argument("--operator", required=True)
    cmd.add_argument("--kind", required=True, choices=specs.CERTIFICATION_KINDS)
    cmd.add_argument("--issued-on", required=True)
    cmd.add_argument("--expires-on", required=True)
    cmd.add_argument("--issuer", default="")
    cmd = leaf(g, "list", "certification_list", "list operator certifications")
    cmd.add_argument("--operator")
    cmd.add_argument("--kind", choices=specs.CERTIFICATION_KINDS)
    cmd = leaf(g, "expiring", "certification_expiring", "certifications expiring soon")
    cmd.add_argument("--within-days", type=int, default=90)
    cmd.add_argument("--as-of")
    cmd = leaf(g, "qualified", "certification_qualified", "operators qualified for work")
    cmd.add_argument("--kind", required=True, choices=specs.CERTIFICATION_KINDS)
    cmd.add_argument("--on-date")

    g = group("shift", "operator shifts")
    cmd = code_leaf(leaf, g, "add", "shift_add", "roster a shift")
    plant_arg(cmd, required=True)
    cmd.add_argument("--operator", required=True)
    cmd.add_argument("--starts-at", required=True)
    cmd.add_argument("--ends-at", required=True)
    cmd.add_argument("--role", default="operator", choices=specs.SHIFT_ROLES)
    cmd = leaf(g, "list", "shift_list", "list shifts")
    plant_arg(cmd)
    cmd.add_argument("--operator")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "coverage", "shift_coverage", "shift coverage for a day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)

    register_flow(leaf, group)

    register_customer(leaf, group)

    register_invoice(leaf, group)

    g = group("report", "operational reports")
    cmd = leaf(g, "plant", "report_plant", "plant report")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "digest", "report_digest", "operations digest")
    cmd.add_argument("--as-of")
    leaf(g, "revenue", "report_revenue", "revenue summary")
    leaf(g, "network", "report_network", "sewer network summary")
    cmd = leaf(g, "rainfall", "report_rainfall", "rainfall and infiltration response")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--wet-threshold-mm", type=float, default=1.0)
    cmd = leaf(g, "overflow-rainfall", "report_overflow_rainfall", "overflows by rainfall")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--wet-threshold-mm", type=float, default=1.0)

    g = group("role", "actor roles and permissions")
    cmd = leaf(g, "set", "role_set", "assign an actor role")
    cmd.add_argument("target_actor")
    cmd.add_argument("role", choices=specs.ACTOR_ROLES)
    leaf(g, "list", "role_list", "list actor roles")
    cmd = leaf(g, "remove", "role_remove", "remove an actor role")
    cmd.add_argument("target_actor")

    cmd = leaf(sub, "audit", "audit_list", "audit trail")
    cmd.add_argument("--entity")
    cmd.add_argument("--entity-code")
    cmd.add_argument("--filter-actor")
    cmd.add_argument("--limit", type=int, default=100)

    g = group("handover", "shift handover")
    cmd = code_leaf(leaf, g, "create", "handover_create", "create a shift handover")
    plant_arg(cmd, required=True)
    cmd.add_argument("--shift-on", required=True)
    cmd.add_argument("--outgoing", required=True)
    cmd.add_argument("--shift-name", default="day", choices=specs.SHIFT_NAMES)
    cmd.add_argument("--incoming", default="")
    cmd.add_argument("--summary", default="")
    cmd.add_argument("--open-issues", default="")
    cmd = leaf(g, "list", "handover_list", "list shift handovers")
    plant_arg(cmd)
    status_filter(cmd, specs.HANDOVER_STATUSES)
    cmd = code_leaf(leaf, g, "acknowledge", "handover_acknowledge", "acknowledge a handover")
    cmd.add_argument("--incoming", default="")
    cmd = leaf(g, "digest", "handover_digest", "unacknowledged handovers")
    plant_arg(cmd)

    g = group("action", "corrective actions")
    cmd = code_leaf(leaf, g, "create", "action_create", "create a corrective action")
    plant_arg(cmd, required=True)
    cmd.add_argument("--title", required=True)
    cmd.add_argument("--owner", default="")
    cmd.add_argument("--due-on")
    cmd.add_argument("--incident")
    cmd = leaf(g, "list", "action_list", "list corrective actions")
    plant_arg(cmd)
    status_filter(cmd, specs.ACTION_STATUSES)
    cmd.add_argument("--owner")
    cmd = code_leaf(leaf, g, "transition", "action_transition", "move a corrective action")
    status_arg(cmd, specs.ACTION_STATUSES)
    cmd.add_argument("--evidence", default="")
    cmd.add_argument("--on-date")
    cmd = leaf(g, "summary", "action_summary", "overdue actions by owner")
    plant_arg(cmd)
    cmd.add_argument("--as-of")

    register_entry(leaf, group)

    register_legionella(leaf, group)

    register_lifting(leaf, group)

    register_noise(leaf, group)

    register_fire(leaf, group)

    register_budget(leaf, group)

    cmd = leaf(sub, "export", "export", "export JSON bundle")
    cmd.add_argument("path")
    cmd = leaf(sub, "export-csv", "export_csv", "export a dataset as CSV")
    cmd.add_argument("dataset", choices=csv_export.DATASETS)
    cmd.add_argument("path")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(sub, "import", "import", "import JSON bundle")
    cmd.add_argument("path")
    cmd = leaf(sub, "backup", "backup", "back up the database")
    cmd.add_argument("path")
    cmd = leaf(sub, "restore", "restore", "restore the database from a backup")
    cmd.add_argument("path")
