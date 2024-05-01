"""CLI handlers for billing commands.

Flow, customer, invoice, payment and budget handlers live here,
mirroring ``cli_parser_billing``. Money text is parsed exactly
to cents before any domain call.
"""

from __future__ import annotations

import argparse

from settlepoint import billing, budget_feed, budgets, hydrology, payments, specs
from settlepoint.cli_support import Handler, Result, call, call_negative, ok
from settlepoint.errors import invalid
from settlepoint.store import Store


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


BILLING_HANDLERS: dict[str, Handler] = {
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
    "budget_set": budget_set,
    "budget_actual": budget_actual,
    "budget_variance": call_negative(
        budgets.variance_report,
        lambda r: bool(r["overspent_categories"] or r["unbudgeted_categories"]),
        "plant",
        "period",
    ),
    "budget_derived": call_negative(budget_feed.derived_actuals, "partial", "plant", "period"),
    "budget_reconcile": call_negative(
        budget_feed.reconcile_actuals,
        lambda r: r["total_unrecorded_cents"] != 0 or r["partial"],
        "plant",
        "period",
    ),
    "budget_post_derived": call_negative(
        budget_feed.post_derived_actuals, "partial", "actor", "plant", "period"
    ),
}
