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
    command,
    register_group,
)

FLOW = CommandGroup(
    "flow",
    "flow readings",
    command(
        "record",
        "record a daily flow",
        PLANT_REQUIRED,
        "date",
        Arg("flow_m3", float),
        Arg("--rainfall-mm", 0.0),
    ),
    command("list", "list flow readings", PLANT_REQUIRED, SINCE, UNTIL),
    command(
        "summary", "summarise flow over a period", PLANT_REQUIRED, SINCE_REQUIRED, UNTIL_REQUIRED
    ),
    command(
        "wet-days",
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
    command("add", "add a customer", CODE, "name"),
    command("list", "list customers"),
)


def register_flow(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, FLOW)


def register_customer(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, CUSTOMER)


INVOICE = CommandGroup(
    "invoice",
    "invoices",
    command(
        "create",
        "create an invoice",
        CODE,
        Arg("--customer", True),
        Arg("--period-start", True),
        Arg("--period-end", True),
        Arg("--line", list, True, help_text="'description|quantity|unit-price', repeatable"),
        "--due-on",
    ),
    command("list", "list invoices", "--customer", Arg("--status", specs.INVOICE_STATUSES)),
    command("show", "show an invoice", CODE),
    command("transition", "move an invoice", CODE, Arg("status", specs.INVOICE_STATUSES)),
    command(
        "pay",
        "record a payment against an invoice",
        CODE,
        Arg("--invoice", True),
        Arg("--paid-on", True),
        Arg("--amount", str, True, help_text="USD amount"),
        Arg("--method", specs.PAYMENT_METHODS, "bank_transfer"),
        Arg("--reference", ""),
    ),
    command("payments", "list invoice payments", "--invoice", "--customer"),
    Command("statement", "customer_statement", "customer statement", Arg("--customer", True)),
    command("aging", "outstanding balances by age", AS_OF),
    Command("follow-up", "collection_follow_up", "customers to chase", AS_OF),
)


def register_invoice(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, INVOICE)


# The monthly period argument every budget report shares.
_PERIOD = Arg("--period", str, True, help_text="YYYY-MM")

BUDGET = CommandGroup(
    "budget",
    "operating budgets",
    command(
        "set",
        "set a monthly category budget",
        CODE,
        PLANT_REQUIRED,
        Arg("--category", specs.BUDGET_CATEGORIES, True),
        _PERIOD,
        Arg("--amount", str, True, help_text="USD amount"),
    ),
    command(
        "actual",
        "record actual spend",
        CODE,
        PLANT_REQUIRED,
        Arg("--category", specs.BUDGET_CATEGORIES, True),
        Arg("--spent-on", True),
        Arg("--amount", str, True, help_text="USD amount, negative for credits"),
        Arg("--description", ""),
    ),
    command("variance", "budget vs actual by category", PLANT_REQUIRED, _PERIOD),
    command("derived", "actuals derived from operational ledgers", PLANT_REQUIRED, _PERIOD),
    command("reconcile", "derived versus recorded actuals", PLANT_REQUIRED, _PERIOD),
    command("post-derived", "post derived actuals (idempotent)", PLANT_REQUIRED, _PERIOD),
)


def register_budget(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, BUDGET)
