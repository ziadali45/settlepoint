"""Flow readings, customers and invoices in exact cents."""

from __future__ import annotations

import pytest

from settlepoint import billing
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_record_flow_reports_utilisation(store: Store, plant: dict[str, object]) -> None:
    reading = billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 21000.0, 4.5)
    assert reading["utilisation_pct"] == 50.0
    with pytest.raises(DomainError) as exc:
        billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 1.0)
    assert exc.value.code == "duplicate"


def test_flow_summary_counts_missing_and_over_design_days(
    store: Store, plant: dict[str, object]
) -> None:
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-01", 40000.0)
    billing.record_flow(store, ACTOR, "NORTH", "2026-03-03", 50000.0, 12.0)
    summary = billing.flow_summary(store, "NORTH", "2026-03-01", "2026-03-03")
    assert summary["expected_days"] == 3
    assert summary["recorded_days"] == 2
    assert summary["missing_days"] == 1
    assert summary["total_flow_m3"] == 90000.0
    assert summary["peak_flow_m3"] == 50000.0
    assert summary["over_design_days"] == 1


def _customer(store: Store) -> None:
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")


def test_invoice_totals_exact_cents(store: Store) -> None:
    _customer(store)
    invoice = billing.create_invoice(
        store,
        ACTOR,
        "INV1",
        "ACME",
        "2026-03-01",
        "2026-03-31",
        [("Trade effluent", 1250.5, 42), ("Fixed charge", 1.0, 9900)],
    )
    # 1250.5 * 42 = 52521 exactly; plus 9900.
    assert invoice["total_cents"] == 62421
    assert invoice["total"] == "624.21"
    assert invoice["status"] == "draft"
    assert [line["line_no"] for line in invoice["lines"]] == [1, 2]


def test_invoice_line_rounding_half_up(store: Store) -> None:
    _customer(store)
    invoice = billing.create_invoice(
        store,
        ACTOR,
        "INV1",
        "ACME",
        "2026-03-01",
        "2026-03-31",
        [("Usage", 0.5, 41)],  # 20.5 cents rounds up to 21
    )
    assert invoice["total_cents"] == 21


def test_invoice_requires_lines_and_valid_period(store: Store) -> None:
    _customer(store)
    with pytest.raises(DomainError):
        billing.create_invoice(store, ACTOR, "INV1", "ACME", "2026-03-01", "2026-03-31", [])
    with pytest.raises(DomainError):
        billing.create_invoice(
            store, ACTOR, "INV1", "ACME", "2026-03-31", "2026-03-01", [("X", 1.0, 100)]
        )


def test_invoice_lifecycle_and_revenue(store: Store) -> None:
    _customer(store)
    billing.create_invoice(
        store, ACTOR, "INV1", "ACME", "2026-03-01", "2026-03-31", [("Usage", 10.0, 100)]
    )
    with pytest.raises(DomainError) as exc:
        billing.transition_invoice(store, ACTOR, "INV1", "paid")
    assert exc.value.code == "invalid_transition"
    billing.transition_invoice(store, ACTOR, "INV1", "issued")
    assert billing.revenue_summary(store)["outstanding_cents"] == 1000
    billing.transition_invoice(store, ACTOR, "INV1", "paid")
    summary = billing.revenue_summary(store)
    assert summary["outstanding_cents"] == 0
    assert summary["collected_cents"] == 1000
    customers = billing.list_customers(store)
    assert customers[0]["outstanding_cents"] == 0
