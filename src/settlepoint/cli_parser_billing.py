"""Argument definitions for billing commands.

Flow recording, customers, invoices and budgets register here;
``cli_parser_admin`` calls each group at its place in the
overall administration command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT_REQUIRED,
    SINCE,
    SINCE_REQUIRED,
    UNTIL,
    UNTIL_REQUIRED,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

FLOW = CommandGroup(
    "flow",
    "flow readings",
    Command(
        "record",
        "flow_record",
        "record a daily flow",
        PLANT_REQUIRED,
        "date",
        Arg("flow_m3", float),
        Arg("--rainfall-mm", 0.0),
    ),
    Command("list", "flow_list", "list flow readings", PLANT_REQUIRED, SINCE, UNTIL),
    Command(
        "summary",
        "flow_summary",
        "summarise flow over a period",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "wet-days",
        "flow_wet_days",
        "wettest days with overflow counts",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
        Arg("--min-rainfall-mm", 10.0),
        Arg("--limit", 100),
    ),
)

CUSTOMER = CommandGroup(
    "customer",
    "billing customers",
    Command("add", "customer_add", "add a customer", CODE, "name"),
    Command("list", "customer_list", "list customers"),
)


def register_flow(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, FLOW)


def register_customer(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CUSTOMER)


INVOICE = CommandGroup(
    "invoice",
    "invoices",
    Command(
        "create",
        "invoice_create",
        "create an invoice",
        CODE,
        Arg("--customer", True),
        Arg("--period-start", True),
        Arg("--period-end", True),
        Arg("--line", list, True, help_text="'description|quantity|unit-price', repeatable"),
        "--due-on",
    ),
    Command(
        "list",
        "invoice_list",
        "list invoices",
        "--customer",
        Arg("--status", specs.INVOICE_STATUSES),
    ),
    Command("show", "invoice_show", "show an invoice", CODE),
    Command(
        "transition",
        "invoice_transition",
        "move an invoice",
        CODE,
        Arg("status", specs.INVOICE_STATUSES),
    ),
    Command(
        "pay",
        "invoice_pay",
        "record a payment against an invoice",
        CODE,
        Arg("--invoice", True),
        Arg("--paid-on", True),
        Arg("--amount", str, True, help_text="USD amount"),
        Arg("--method", specs.PAYMENT_METHODS, "bank_transfer"),
        Arg("--reference", ""),
    ),
    Command("payments", "invoice_payments", "list invoice payments", "--invoice", "--customer"),
    Command("statement", "customer_statement", "customer statement", Arg("--customer", True)),
    Command("aging", "invoice_aging", "outstanding balances by age", AS_OF),
    Command("follow-up", "collection_follow_up", "customers to chase", AS_OF),
)


def register_invoice(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, INVOICE)


BUDGET = CommandGroup(
    "budget",
    "operating budgets",
    Command(
        "set",
        "budget_set",
        "set a monthly category budget",
        CODE,
        PLANT_REQUIRED,
        Arg("--category", specs.BUDGET_CATEGORIES, True),
        Arg("--period", str, True, help_text="YYYY-MM"),
        Arg("--amount", str, True, help_text="USD amount"),
    ),
    Command(
        "actual",
        "budget_actual",
        "record actual spend",
        CODE,
        PLANT_REQUIRED,
        Arg("--category", specs.BUDGET_CATEGORIES, True),
        Arg("--spent-on", True),
        Arg("--amount", str, True, help_text="USD amount, negative for credits"),
        Arg("--description", ""),
    ),
    Command(
        "variance",
        "budget_variance",
        "budget vs actual by category",
        PLANT_REQUIRED,
        Arg("--period", str, True, help_text="YYYY-MM"),
    ),
    Command(
        "derived",
        "budget_derived",
        "actuals derived from operational ledgers",
        PLANT_REQUIRED,
        Arg("--period", str, True, help_text="YYYY-MM"),
    ),
    Command(
        "reconcile",
        "budget_reconcile",
        "derived versus recorded actuals",
        PLANT_REQUIRED,
        Arg("--period", str, True, help_text="YYYY-MM"),
    ),
    Command(
        "post-derived",
        "budget_post_derived",
        "post derived actuals (idempotent)",
        PLANT_REQUIRED,
        Arg("--period", str, True, help_text="YYYY-MM"),
    ),
)


def register_budget(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, BUDGET)
