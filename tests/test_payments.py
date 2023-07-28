"""Invoice payments: part-payment, overpayment refusal, aging."""

from __future__ import annotations

import pytest

from settlepoint import billing, payments
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def invoice(store: Store) -> dict[str, object]:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    created = billing.create_invoice(
        store, ACTOR, "INV1", "ACME", "2026-03-01", "2026-03-31", [("Usage", 10.0, 1000)]
    )
    billing.transition_invoice(store, ACTOR, "INV1", "issued")
    return created


def test_issue_sets_due_date_thirty_days_after_period(
    store: Store, invoice: dict[str, object]
) -> None:
    issued = billing.get_invoice(store, "INV1")
    assert issued["due_on"] == "2026-04-30"
    assert issued["balance_cents"] == 10000


def test_part_payment_then_settlement(store: Store, invoice: dict[str, object]) -> None:
    first = payments.record_payment(
        store, ACTOR, "PAY1", "INV1", "2026-04-10", 4000, reference="BANK-1"
    )
    assert first["invoice_status"] == "part_paid"
    assert first["balance_cents"] == 6000
    assert first["amount"] == "40.00"
    second = payments.record_payment(
        store, ACTOR, "PAY2", "INV1", "2026-04-20", 6000, method="card"
    )
    assert second["invoice_status"] == "paid"
    assert second["balance_cents"] == 0
    settled = billing.get_invoice(store, "INV1")
    assert settled["status"] == "paid"
    assert settled["paid_cents"] == 10000
    listed = payments.list_payments(store, invoice_code="INV1")
    assert [row["code"] for row in listed] == ["PAY1", "PAY2"]
    summary = payments.payment_summary(store, "2026-04-01", "2026-04-30")
    assert summary["collected_cents"] == 10000
    assert summary["payments"] == 2


def test_payment_refusals(store: Store, invoice: dict[str, object]) -> None:
    with pytest.raises(DomainError):
        payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-10", 10001)
    with pytest.raises(DomainError):
        payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-10", 0)
    with pytest.raises(DomainError):
        payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-10", 100, method="barter")
    billing.create_invoice(
        store, ACTOR, "INV2", "ACME", "2026-04-01", "2026-04-30", [("Usage", 1.0, 500)]
    )
    with pytest.raises(DomainError):
        payments.record_payment(store, ACTOR, "PAY2", "INV2", "2026-05-01", 500)


def test_statement_and_aging_buckets(store: Store, invoice: dict[str, object]) -> None:
    payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-10", 2500)
    statement = payments.customer_statement(store, "ACME")
    assert statement["invoiced_cents"] == 10000
    assert statement["paid_cents"] == 2500
    assert statement["outstanding_cents"] == 7500
    assert statement["open_invoices"] == 1
    current = payments.aging_report(store, "2026-04-30")
    assert current["buckets"]["current"]["balance_cents"] == 7500
    assert current["overdue_cents"] == 0
    late = payments.aging_report(store, "2026-06-15")
    assert late["buckets"]["31_60"]["balance_cents"] == 7500
    assert late["overdue_invoices"] == 1
    assert late["oldest_days_overdue"] == 46
    follow_up = payments.collection_follow_up(store, "2026-06-15")
    assert follow_up[0]["customer_code"] == "ACME"
    assert follow_up[0]["suggested_action"] == "second reminder with statement"
    assert follow_up[0]["invoice_codes"] == ["INV1"]
    assert payments.collection_follow_up(store, "2026-04-01") == []


def test_aging_buckets_boundaries(store: Store, invoice: dict[str, object]) -> None:
    # Due 2026-04-30; walk each bucket boundary.
    cases = [
        ("2026-05-30", "1_30"),
        ("2026-05-31", "31_60"),
        ("2026-06-29", "31_60"),
        ("2026-06-30", "61_90"),
        ("2026-07-29", "61_90"),
        ("2026-07-30", "over_90"),
    ]
    for as_of, bucket in cases:
        report = payments.aging_report(store, as_of)
        assert report["buckets"][bucket]["invoices"] == 1, as_of
    follow_up = payments.collection_follow_up(store, "2026-08-15")
    assert follow_up[0]["suggested_action"] == "escalate: consider suspending consents"
    follow_up = payments.collection_follow_up(store, "2026-07-15")
    assert follow_up[0]["suggested_action"] == "formal demand letter"
    follow_up = payments.collection_follow_up(store, "2026-05-15")
    assert follow_up[0]["suggested_action"] == "friendly reminder"


def test_payment_summary_window_and_methods(store: Store, invoice: dict[str, object]) -> None:
    payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-10", 3000, method="cheque")
    payments.record_payment(store, ACTOR, "PAY2", "INV1", "2026-05-10", 2000, method="cheque")
    april = payments.payment_summary(store, "2026-04-01", "2026-04-30")
    assert april["collected_cents"] == 3000
    assert april["by_method"][0]["method"] == "cheque"
    everything = payments.payment_summary(store)
    assert everything["collected_cents"] == 5000
    assert everything["collected"] == "50.00"
    by_customer = payments.list_payments(store, customer_code="ACME")
    assert [row["code"] for row in by_customer] == ["PAY1", "PAY2"]
    single = payments.get_payment(store, "PAY1")
    assert single["amount"] == "30.00"
