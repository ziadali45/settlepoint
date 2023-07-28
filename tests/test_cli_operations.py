"""Operations CLI handlers through the real entry point.

Each command group is exercised end to end (JSON and exit codes) so
handler wiring mistakes surface here, not in production use.
"""

from __future__ import annotations

from collections.abc import Callable

from tests.conftest import CliRunner


def test_unit_and_asset_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "unit",
        "add",
        "AER1",
        "--plant",
        "NORTH",
        "Aeration",
        "--kind",
        "aeration_basin",
        "--capacity-m3d",
        "30000",
    )
    assert payload["status"] == "in_service"  # type: ignore[index]
    payload = cli_ok("unit", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["AER1"]  # type: ignore[union-attr]
    payload = cli_ok("unit", "status", "AER1", "maintenance")
    assert payload["status"] == "maintenance"  # type: ignore[index]
    payload = cli_ok("plant", "capacity", "NORTH")
    assert payload["bottleneck_m3d"] == 0  # type: ignore[index]
    cli_ok(
        "asset",
        "add",
        "PMP1",
        "--plant",
        "NORTH",
        "Feed pump",
        "--kind",
        "pump",
        "--unit",
        "AER1",
        "--criticality",
        "high",
        "--next-service-on",
        "2026-01-01",
    )
    payload = cli_ok("asset", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["PMP1"]  # type: ignore[union-attr]
    payload = cli_ok("asset", "show", "PMP1")
    assert payload["criticality"] == "high"  # type: ignore[index]
    code, payload = cli("asset", "service-due", "--as-of", "2026-02-01")
    assert code == 1
    assert [row["code"] for row in payload] == ["PMP1"]  # type: ignore[union-attr]
    payload = cli_ok("asset", "service", "PMP1", "--next-service-on", "2027-01-01")
    assert payload["next_service_on"] == "2027-01-01"  # type: ignore[index]
    payload = cli_ok("asset", "status", "PMP1", "degraded")
    assert payload["status"] == "degraded"  # type: ignore[index]
    payload = cli_ok("plant", "status", "NORTH", "offline")
    assert payload["status"] == "offline"  # type: ignore[index]


def test_permit_sample_and_removal_cli(cli_ok: Callable[..., object]) -> None:
    cli_ok(
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    payload = cli_ok("permit", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["PER1"]  # type: ignore[union-attr]
    cli_ok("permit", "limit-add", "PER1", "bod5", "25", "mg/L")
    payload = cli_ok("permit", "limits", "PER1")
    assert payload[0]["limit_value"] == 25  # type: ignore[index]
    payload = cli_ok("permit", "status", "PER1", "suspended")
    assert payload["status"] == "suspended"  # type: ignore[index]
    cli_ok("permit", "status", "PER1", "active")
    cli_ok(
        "sample",
        "add",
        "S-IN",
        "--plant",
        "NORTH",
        "--point",
        "influent",
        "--sampled-at",
        "2026-03-01T08:00:00Z",
        "--sampler",
        "sam",
    )
    cli_ok("sample", "result-add", "S-IN", "bod5", "200", "mg/L")
    cli_ok(
        "sample",
        "add",
        "S-OUT",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-01T09:00:00Z",
        "--sampler",
        "sam",
    )
    cli_ok("sample", "result-add", "S-OUT", "bod5", "10", "mg/L")
    payload = cli_ok("sample", "list", "--plant", "NORTH")
    assert len(payload) == 2  # type: ignore[arg-type]
    payload = cli_ok("sample", "results", "S-OUT")
    assert payload[0]["value"] == 10  # type: ignore[index]
    payload = cli_ok(
        "removal", "--plant", "NORTH", "--parameter", "bod5", "--on-date", "2026-03-01"
    )
    assert payload["removal_pct"] == 95.0  # type: ignore[index]


def test_chemical_and_stock_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "chemical",
        "add",
        "FECL3",
        "Ferric chloride",
        "--unit",
        "kg",
        "--reorder-level",
        "100",
        "--unit-cost",
        "0.80",
    )
    assert payload["unit_cost_cents"] == 80  # type: ignore[index]
    payload = cli_ok("chemical", "list")
    assert [row["code"] for row in payload] == ["FECL3"]  # type: ignore[union-attr]
    cli_ok("stock", "receive", "--plant", "NORTH", "--chemical", "FECL3", "500")
    payload = cli_ok("stock", "dose", "--plant", "NORTH", "--chemical", "FECL3", "450")
    assert payload["quantity"] == 50  # type: ignore[index]
    payload = cli_ok("stock", "list", "--plant", "NORTH")
    assert payload[0]["quantity"] == 50  # type: ignore[index]
    code, payload = cli("stock", "reorder", "--plant", "NORTH")
    assert code == 1
    assert [row["chemical_code"] for row in payload] == ["FECL3"]  # type: ignore[union-attr]
    payload = cli_ok(
        "stock", "adjust", "--plant", "NORTH", "--chemical", "FECL3", "10", "--reason", "adjustment"
    )
    assert payload["quantity"] == 60  # type: ignore[index]
    payload = cli_ok("stock", "movements", "--plant", "NORTH")
    assert len(payload) == 3  # type: ignore[arg-type]


def test_schedule_and_custody_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "schedule",
        "add",
        "SCH1",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--parameter",
        "bod5",
        "--frequency-days",
        "7",
        "--starts-on",
        "2026-03-01",
    )
    assert payload["next_due_on"] == "2026-03-01"  # type: ignore[index]
    code, payload = cli("schedule", "due", "--as-of", "2026-03-03")
    assert code == 1
    assert payload[0]["days_overdue"] == 2  # type: ignore[index]
    cli_ok(
        "sample",
        "add",
        "S1",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-03T08:00:00Z",
        "--sampler",
        "sam",
    )
    code, payload = cli("schedule", "complete", "SCH1", "--sample", "S1")
    assert code == 1  # sampled two days late
    assert payload["next_due_on"] == "2026-03-10"  # type: ignore[index]
    payload = cli_ok("schedule", "list", "--plant", "NORTH", "--active-only")
    assert payload[0]["code"] == "SCH1"  # type: ignore[index]
    cli_ok(
        "sample", "custody", "S1", "--from", "sam", "--to", "lab", "--at", "2026-03-03T12:00:00Z"
    )
    payload = cli_ok("sample", "custody-chain", "S1")
    assert payload["current_holder"] == "lab"  # type: ignore[index]
    payload = cli_ok("schedule", "deactivate", "SCH1")
    assert payload["active"] == 0  # type: ignore[index]
    payload = cli_ok("schedule", "activate", "SCH1")
    assert payload["active"] == 1  # type: ignore[index]


def test_asset_life_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok(
        "asset",
        "add",
        "PUMP1",
        "--plant",
        "NORTH",
        "Inlet pump",
        "--kind",
        "pump",
        "--installed-on",
        "2020-01-01",
    )
    payload = cli_ok(
        "asset",
        "financials",
        "PUMP1",
        "--purchase-cost",
        "10000.00",
        "--useful-life-years",
        "10",
        "--residual-value",
        "1000.00",
        "--replacement-cost",
        "12000.00",
    )
    assert payload["purchase_cost_cents"] == 1_000_000  # type: ignore[index]
    payload = cli_ok("asset", "depreciation", "PUMP1", "--as-of", "2025-01-01")
    assert payload["book_value_cents"] == 549_815  # type: ignore[index]
    code, payload = cli("asset", "forecast", "--plant", "NORTH", "--as-of", "2026-01-01")
    assert code == 0
    assert payload["forecast_total_cents"] == 1_200_000  # type: ignore[index]
    code, payload = cli("asset", "depreciation", "PUMP1", "--as-of", "2031-01-01")
    assert code == 1
    assert payload["past_end_of_life"] is True  # type: ignore[index]


def test_permit_renewal_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok(
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Environment Agency",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2027-12-31",
    )
    code, payload = cli("permit", "expiring", "--within-days", "365", "--as-of", "2027-06-01")
    assert code == 1
    assert payload[0]["open_renewal"] is None  # type: ignore[index]
    cli_ok(
        "permit", "renewal-add", "REN1", "--permit", "PER1", "--requested-expires-on", "2030-12-31"
    )
    payload = cli_ok("permit", "renewals", "--permit", "PER1")
    assert payload[0]["status"] == "draft"  # type: ignore[index]
    cli_ok("permit", "renewal-transition", "REN1", "submitted", "--on-date", "2027-06-01")
    payload = cli_ok("permit", "renewal-transition", "REN1", "approved", "--on-date", "2027-09-01")
    assert payload["permit_expires_on"] == "2030-12-31"  # type: ignore[index]


def test_dosing_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    from settlepoint import specs

    cli_ok("chemical", "add", "FECL3", "Ferric chloride", "--unit", "kg")
    payload = cli_ok(
        "stock",
        "dosing-target",
        "--plant",
        "NORTH",
        "--chemical",
        "FECL3",
        "--target-mg-per-l",
        "10",
    )
    assert payload["target_mg_per_l"] == 10.0  # type: ignore[index]
    today = specs.now_utc().date().isoformat()
    payload = cli_ok(
        "stock",
        "dosing-check",
        "--plant",
        "NORTH",
        "--chemical",
        "FECL3",
        "--since",
        today,
        "--until",
        today,
    )
    assert payload["breach_days"] == 0  # type: ignore[index]


def test_alarm_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    code, payload = cli(
        "alarm",
        "raise",
        "AL1",
        "--plant",
        "NORTH",
        "--source",
        "blower-2 trip",
        "--severity",
        "critical",
        "--raised-at",
        "2026-03-01T08:00:00+00:00",
    )
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["status"] == "active"
    code, payload = cli(
        "alarm", "summary", "--plant", "NORTH", "--as-of", "2026-03-01T09:00:00+00:00"
    )
    assert code == 1
    assert isinstance(payload, dict)
    assert len(payload["escalated"]) == 1
    payload = cli_ok("alarm", "acknowledge", "AL1", "--at", "2026-03-01T08:10:00+00:00")
    assert payload["status"] == "acknowledged"  # type: ignore[index]
    payload = cli_ok("alarm", "clear", "AL1", "--at", "2026-03-01T10:00:00+00:00")
    assert payload["status"] == "cleared"  # type: ignore[index]
    payload = cli_ok("alarm", "list", "--plant", "NORTH")
    assert payload[0]["code"] == "AL1"  # type: ignore[index]


def test_metrics_and_data_quality_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    payload = cli_ok("metrics")
    assert payload["format"] == "json"  # type: ignore[index]
    payload = cli_ok("metrics", "--format", "prometheus")
    assert "settlepoint_up 1" in payload["text"]  # type: ignore[index]
    code, payload = cli("data-quality", "--as-of", "2026-03-15")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["total_issues"] >= 1


def test_purchase_order_and_forecast_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("chemical", "add", "FERRIC", "Ferric chloride", "--unit", "kg")
    payload = cli_ok(
        "purchase-order",
        "create",
        "PO1",
        "--plant",
        "NORTH",
        "--supplier",
        "ChemSupply",
        "--line",
        "FERRIC|1000|2.50",
        "--expected-on",
        "2026-03-10",
    )
    assert payload["total_cents"] == 250000  # type: ignore[index]
    cli_ok("purchase-order", "transition", "PO1", "ordered", "--on-date", "2026-03-01")
    code, payload = cli("purchase-order", "late", "--as-of", "2026-03-15")
    assert code == 1
    assert isinstance(payload, list)
    assert payload[0]["days_late"] == 5
    payload = cli_ok(
        "purchase-order",
        "receive",
        "PO1",
        "--line",
        "1",
        "--quantity",
        "1000",
        "--on-date",
        "2026-03-16",
    )
    assert payload["status"] == "received"  # type: ignore[index]
    payload = cli_ok("purchase-order", "show", "PO1")
    assert payload["lines"][0]["received_quantity"] == 1000.0  # type: ignore[index]
    payload = cli_ok("purchase-order", "list", "--plant", "NORTH")
    assert payload[0]["code"] == "PO1"  # type: ignore[index]
    code, payload = cli("stock", "forecast", "--plant", "NORTH", "--chemical", "FERRIC")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["forecastable"] is False
    code, payload = cli("stock", "forecast-all", "--plant", "NORTH")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["unforecastable"] == ["FERRIC"]


def test_asset_condition_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("asset", "add", "BLOWER1", "--plant", "NORTH", "Blower 1", "--kind", "blower")
    payload = cli_ok(
        "asset",
        "assess",
        "CA1",
        "--asset",
        "BLOWER1",
        "--assessed-on",
        "2024-01-01",
        "--grade",
        "2",
    )
    assert payload["grade_label"] == "good"  # type: ignore[index]
    cli_ok(
        "asset",
        "assess",
        "CA2",
        "--asset",
        "BLOWER1",
        "--assessed-on",
        "2026-01-01",
        "--grade",
        "3",
    )
    payload = cli_ok("asset", "condition", "BLOWER1", "--as-of", "2026-01-01")
    assert payload["latest_grade"] == 3  # type: ignore[index]
    payload = cli_ok("asset", "condition-overview", "--plant", "NORTH")
    assert payload["assessed"] == 1  # type: ignore[index]


def test_permit_statistics_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok(
        "permit",
        "add",
        "PERMIT1",
        "--plant",
        "NORTH",
        "--authority",
        "EA",
        "--issued-on",
        "2026-01-01",
        "--expires-on",
        "2030-12-31",
    )
    cli_ok("permit", "limit-add", "PERMIT1", "bod5", "25", "mg/L")
    cli_ok(
        "sample",
        "add",
        "S1",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--sampled-at",
        "2026-03-01T09:00:00+00:00",
        "--sampler",
        "alice",
    )
    cli_ok("sample", "result-add", "S1", "bod5", "10", "mg/L")
    payload = cli_ok("permit", "statistics", "PERMIT1", "--parameter", "bod5")
    assert payload["samples"] == 1  # type: ignore[index]
    assert payload["percentile_compliant"] is True  # type: ignore[index]
