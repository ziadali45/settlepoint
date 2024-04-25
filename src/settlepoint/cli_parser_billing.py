"""Argument definitions for billing commands.

Flow recording, customers, invoices and budgets register here;
``cli_parser_admin`` calls each group at its place in the
overall administration command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def register_flow(leaf: Leaf, group: Group) -> None:
    g = group("flow", "flow readings")
    cmd = leaf(g, "record", "flow_record", "record a daily flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("date")
    cmd.add_argument("flow_m3", type=float)
    cmd.add_argument("--rainfall-mm", type=float, default=0.0)
    cmd = leaf(g, "list", "flow_list", "list flow readings")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "flow_summary", "summarise flow over a period")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "wet-days", "flow_wet_days", "wettest days with overflow counts")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd.add_argument("--min-rainfall-mm", type=float, default=10.0)
    cmd.add_argument("--limit", type=int, default=100)


def register_customer(leaf: Leaf, group: Group) -> None:
    g = group("customer", "billing customers")
    cmd = code_leaf(leaf, g, "add", "customer_add", "add a customer")
    cmd.add_argument("name")
    leaf(g, "list", "customer_list", "list customers")


def register_invoice(leaf: Leaf, group: Group) -> None:
    g = group("invoice", "invoices")
    cmd = code_leaf(leaf, g, "create", "invoice_create", "create an invoice")
    cmd.add_argument("--customer", required=True)
    cmd.add_argument("--period-start", required=True)
    cmd.add_argument("--period-end", required=True)
    cmd.add_argument(
        "--line",
        action="append",
        required=True,
        help="'description|quantity|unit-price', repeatable",
    )
    cmd.add_argument("--due-on")
    cmd = leaf(g, "list", "invoice_list", "list invoices")
    cmd.add_argument("--customer")
    status_filter(cmd, specs.INVOICE_STATUSES)
    code_leaf(leaf, g, "show", "invoice_show", "show an invoice")
    cmd = code_leaf(leaf, g, "transition", "invoice_transition", "move an invoice")
    status_arg(cmd, specs.INVOICE_STATUSES)
    cmd = code_leaf(leaf, g, "pay", "invoice_pay", "record a payment against an invoice")
    cmd.add_argument("--invoice", required=True)
    cmd.add_argument("--paid-on", required=True)
    cmd.add_argument("--amount", required=True, help="USD amount")
    cmd.add_argument("--method", default="bank_transfer", choices=specs.PAYMENT_METHODS)
    cmd.add_argument("--reference", default="")
    cmd = leaf(g, "payments", "invoice_payments", "list invoice payments")
    cmd.add_argument("--invoice")
    cmd.add_argument("--customer")
    cmd = leaf(g, "statement", "customer_statement", "customer statement")
    cmd.add_argument("--customer", required=True)
    cmd = leaf(g, "aging", "invoice_aging", "outstanding balances by age")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "follow-up", "collection_follow_up", "customers to chase")
    cmd.add_argument("--as-of")
