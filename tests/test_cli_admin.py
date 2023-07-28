"""Administration CLI handlers through the real entry point."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

import pytest

from settlepoint.cli_handlers_admin import restore
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import CliRunner


def test_work_order_and_incident_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "work-order",
        "add",
        "WO1",
        "--plant",
        "NORTH",
        "Inspect screens",
        "--priority",
        "high",
        "--due-on",
        "2026-01-01",
        "--assignee",
        "bob",
    )
    assert payload["status"] == "open"  # type: ignore[index]
    payload = cli_ok("work-order", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["WO1"]  # type: ignore[union-attr]
    code, payload = cli("work-order", "overdue", "--as-of", "2026-02-01")
    assert code == 1
    assert [row["code"] for row in payload] == ["WO1"]  # type: ignore[union-attr]
    payload = cli_ok("work-order", "transition", "WO1", "in_progress")
    assert payload["status"] == "in_progress"  # type: ignore[index]
    payload = cli_ok("work-order", "transition", "WO1", "completed", "--cost", "125.50")
    assert payload["cost_cents"] == 12550  # type: ignore[index]
    cli_ok(
        "incident",
        "add",
        "INC1",
        "--plant",
        "NORTH",
        "Foam overflow",
        "--severity",
        "major",
        "--description",
        "Foam on clarifier",
    )
    payload = cli_ok("incident", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["INC1"]  # type: ignore[union-attr]
    payload = cli_ok("incident", "transition", "INC1", "contained")
    assert payload["status"] == "contained"  # type: ignore[index]
    payload = cli_ok("incident", "transition", "INC1", "closed", "--resolution", "Dosed antifoam")
    assert payload["status"] == "closed"  # type: ignore[index]
    assert payload["resolution"] == "Dosed antifoam"  # type: ignore[index]


def test_operator_and_shift_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok("operator", "add", "OP1", "Olga Operator", "--licence-level", "senior")
    assert payload["active"] == 1  # type: ignore[index]
    payload = cli_ok("operator", "list", "--active-only")
    assert [row["code"] for row in payload] == ["OP1"]  # type: ignore[union-attr]
    cli_ok(
        "shift",
        "add",
        "SH1",
        "--plant",
        "NORTH",
        "--operator",
        "OP1",
        "--starts-at",
        "2026-03-01T06:00:00Z",
        "--ends-at",
        "2026-03-01T14:00:00Z",
        "--role",
        "senior_operator",
    )
    payload = cli_ok("shift", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["SH1"]  # type: ignore[union-attr]
    payload = cli_ok("shift", "coverage", "--plant", "NORTH", "--on-date", "2026-03-01")
    assert payload["total_shifts"] == 1  # type: ignore[index]
    code, payload = cli("shift", "coverage", "--plant", "NORTH", "--on-date", "2026-03-02")
    assert code == 1
    assert payload["total_shifts"] == 0  # type: ignore[index]
    payload = cli_ok("operator", "deactivate", "OP1")
    assert payload["active"] == 0  # type: ignore[index]
    payload = cli_ok("operator", "activate", "OP1")
    assert payload["active"] == 1  # type: ignore[index]


def test_flow_billing_and_report_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "flow", "record", "--plant", "NORTH", "2026-03-01", "40000", "--rainfall-mm", "12.5"
    )
    assert payload["utilisation_pct"] == round(100.0 * 40000 / 42000, 2)  # type: ignore[index]
    payload = cli_ok("flow", "list", "--plant", "NORTH")
    assert len(payload) == 1  # type: ignore[arg-type]
    code, payload = cli(
        "flow", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert code == 1
    assert payload["missing_days"] == 30  # type: ignore[index]
    cli_ok("customer", "add", "ACME", "Acme Foods")
    payload = cli_ok("customer", "list")
    assert [row["code"] for row in payload] == ["ACME"]  # type: ignore[union-attr]
    cli_ok(
        "invoice",
        "create",
        "INV1",
        "--customer",
        "ACME",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--line",
        "Trade effluent|100|0.42",
    )
    payload = cli_ok("invoice", "list", "--customer", "ACME")
    assert [row["code"] for row in payload] == ["INV1"]  # type: ignore[union-attr]
    payload = cli_ok("invoice", "show", "INV1")
    assert payload["total_cents"] == 4200  # type: ignore[index]
    payload = cli_ok("invoice", "transition", "INV1", "issued")
    assert payload["status"] == "issued"  # type: ignore[index]
    payload = cli_ok("report", "revenue")
    assert payload["outstanding_cents"] == 4200  # type: ignore[index]
    payload = cli_ok("report", "plant", "--plant", "NORTH")
    assert payload["plant"]["code"] == "NORTH"  # type: ignore[index]
    payload = cli_ok("report", "digest", "--as-of", "2026-03-02")
    assert "attention_count" in payload  # type: ignore[operator]
    payload = cli_ok("audit", "--entity", "invoice")
    assert payload[0]["entity_code"] == "INV1"  # type: ignore[index]


def test_rainfall_reports_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "30000")
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-02", "46000", "--rainfall-mm", "20")
    code, payload = cli(
        "report", "rainfall", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-02"
    )
    assert code == 1  # over design flow on the wet day
    assert payload["infiltration_uplift_m3"] == 16000.0  # type: ignore[index]
    code, payload = cli(
        "flow", "wet-days", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-02"
    )
    assert code == 0
    assert payload[0]["reading_date"] == "2026-03-02"  # type: ignore[index]
    code, payload = cli(
        "report",
        "overflow-rainfall",
        "--plant",
        "NORTH",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-02",
    )
    assert code == 0
    assert payload["event_count"] == 0  # type: ignore[index]


def test_restore_handler_refuses_open_store(tmp_path: Path) -> None:
    # The CLI entry point restores without opening the target; the
    # registry handler must never overwrite a live database.
    with Store(tmp_path / "live.db") as store:
        with pytest.raises(DomainError) as exc:
            restore(store, argparse.Namespace(path=str(tmp_path / "backup.db")))
        assert exc.value.code == "invalid_input"


def test_certification_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("operator", "add", "OP1", "Omar Operator", "--licence-level", "senior")
    payload = cli_ok(
        "certification",
        "add",
        "CERT1",
        "--operator",
        "OP1",
        "--kind",
        "confined_space",
        "--issued-on",
        "2025-01-01",
        "--expires-on",
        "2027-06-01",
    )
    assert payload["operator_code"] == "OP1"  # type: ignore[index]
    payload = cli_ok("certification", "list", "--operator", "OP1")
    assert payload[0]["code"] == "CERT1"  # type: ignore[index]
    payload = cli_ok(
        "certification", "qualified", "--kind", "confined_space", "--on-date", "2026-03-01"
    )
    assert payload[0]["operator_code"] == "OP1"  # type: ignore[index]
    code, payload = cli("certification", "expiring", "--within-days", "90", "--as-of", "2027-05-01")
    assert code == 1
    assert payload[0]["days_left"] == 31  # type: ignore[index]


def test_export_csv_cli(cli: CliRunner, cli_ok: Callable[..., object], tmp_path: Path) -> None:
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "40000", "--rainfall-mm", "5")
    target = tmp_path / "flow.csv"
    payload = cli_ok("export-csv", "flow", str(target), "--plant", "NORTH")
    assert payload["rows"] == 1  # type: ignore[index]
    assert "NORTH,2026-03-01,40000.0,5.0" in target.read_text(encoding="utf-8")


def test_work_order_costing_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("asset", "add", "PUMP1", "--plant", "NORTH", "Feed pump", "--kind", "pump")
    cli_ok("work-order", "add", "WO1", "--plant", "NORTH", "Replace seals", "--asset", "PUMP1")
    cli_ok("work-order", "estimate", "WO1", "--amount", "150.00")
    payload = cli_ok(
        "work-order",
        "labour-add",
        "WO1",
        "--worked-on",
        "2026-03-01",
        "--hours",
        "2.5",
        "--rate",
        "45.00",
    )
    assert payload["cost_cents"] == 11250  # type: ignore[index]
    cli_ok("work-order", "part-add", "WO1", "Seal kit", "--quantity", "3", "--unit-cost", "19.99")
    code, payload = cli("work-order", "cost", "WO1")
    assert code == 1  # 172.47 against a 150.00 estimate
    assert isinstance(payload, dict)
    assert payload["total_cents"] == 17247
    payload = cli_ok("work-order", "asset-cost", "PUMP1")
    assert payload["lifetime_cost_cents"] == 17247  # type: ignore[index]
    code, payload = cli("work-order", "cost-summary", "--plant", "NORTH")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["labour_cents"] == 11250


def test_invoice_payments_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("customer", "add", "ACME", "Acme Foods")
    cli_ok(
        "invoice",
        "create",
        "INV1",
        "--customer",
        "ACME",
        "--period-start",
        "2026-03-01",
        "--period-end",
        "2026-03-31",
        "--line",
        "Usage|10|10.00",
    )
    payload = cli_ok("invoice", "transition", "INV1", "issued")
    assert payload["due_on"] == "2026-04-30"  # type: ignore[index]
    payload = cli_ok(
        "invoice",
        "pay",
        "PAY1",
        "--invoice",
        "INV1",
        "--paid-on",
        "2026-04-10",
        "--amount",
        "40.00",
    )
    assert payload["invoice_status"] == "part_paid"  # type: ignore[index]
    code, payload = cli("invoice", "statement", "--customer", "ACME")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["outstanding_cents"] == 6000
    code, payload = cli("invoice", "aging", "--as-of", "2026-06-15")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["overdue_cents"] == 6000
    code, payload = cli("invoice", "follow-up", "--as-of", "2026-06-15")
    assert code == 1
    assert isinstance(payload, list)
    assert payload[0]["customer_code"] == "ACME"
    payload = cli_ok("invoice", "payments", "--invoice", "INV1")
    assert payload[0]["code"] == "PAY1"  # type: ignore[index]


def test_handover_action_budget_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "handover",
        "create",
        "HO1",
        "--plant",
        "NORTH",
        "--shift-on",
        "2026-03-01",
        "--outgoing",
        "alice",
        "--summary",
        "Quiet night",
    )
    assert payload["status"] == "open"  # type: ignore[index]
    code, payload = cli("handover", "digest", "--plant", "NORTH")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["unacknowledged"] == 1
    payload = cli_ok("handover", "acknowledge", "HO1", "--incoming", "bob")
    assert payload["status"] == "acknowledged"  # type: ignore[index]
    payload = cli_ok("handover", "list", "--plant", "NORTH")
    assert payload[0]["code"] == "HO1"  # type: ignore[index]

    payload = cli_ok(
        "action",
        "create",
        "CA1",
        "--plant",
        "NORTH",
        "--title",
        "Fit monitor",
        "--owner",
        "alice",
        "--due-on",
        "2026-03-10",
    )
    assert payload["status"] == "open"  # type: ignore[index]
    code, payload = cli("action", "summary", "--plant", "NORTH", "--as-of", "2026-03-15")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["overdue"] == 1
    payload = cli_ok(
        "action", "transition", "CA1", "done", "--evidence", "Fitted", "--on-date", "2026-03-16"
    )
    assert payload["status"] == "done"  # type: ignore[index]
    payload = cli_ok("action", "list", "--plant", "NORTH", "--status", "done")
    assert payload[0]["code"] == "CA1"  # type: ignore[index]

    cli_ok(
        "budget",
        "set",
        "B1",
        "--plant",
        "NORTH",
        "--category",
        "chemicals",
        "--period",
        "2026-03",
        "--amount",
        "1000.00",
    )
    cli_ok(
        "budget",
        "actual",
        "A1",
        "--plant",
        "NORTH",
        "--category",
        "chemicals",
        "--spent-on",
        "2026-03-05",
        "--amount",
        "1200.00",
    )
    code, payload = cli("budget", "variance", "--plant", "NORTH", "--period", "2026-03")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["overspent_categories"] == ["chemicals"]
