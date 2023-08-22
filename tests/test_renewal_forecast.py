"""Renewal forecasting: lead times, start-by dates, risk bands."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import billing, compliance, renewal_forecast, renewals, trade
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    compliance.create_permit(
        store, ACTOR, "PER1", "NORTH", "Environment Agency", "2021-01-01", "2026-12-31"
    )
    compliance.create_permit(
        store, ACTOR, "PER2", "NORTH", "Environment Agency", "2021-01-01", "2028-06-30"
    )
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    trade.create_consent(store, ACTOR, "CON1", "ACME", "NORTH", "2024-01-01", "2026-09-30", 500.0)


def _decided_renewal(
    store: Store, code: str, permit: str, submitted: str, decided: str, outcome: str
) -> None:
    renewals.create_renewal(store, ACTOR, code, permit, "2031-12-31")
    renewals.transition_renewal(store, ACTOR, code, "submitted", on_date=submitted)
    renewals.transition_renewal(store, ACTOR, code, outcome, on_date=decided)


def test_lead_time_history_percentiles(store: Store, seeded: None) -> None:
    empty = renewal_forecast.lead_time_history(store)
    assert empty["partial"] is True
    assert empty["p90_lead_days"] is None
    # Approval extends PER1 expiry, so decide against PER2-style permits
    # one at a time using rejected outcomes to keep expiries intact.
    _decided_renewal(store, "R1", "PER1", "2025-01-01", "2025-03-02", "rejected")  # 60 days
    _decided_renewal(store, "R2", "PER1", "2025-04-01", "2025-07-30", "rejected")  # 120 days
    history = renewal_forecast.lead_time_history(store)
    assert history["lead_days"] == [60, 120]
    assert history["mean_lead_days"] == 90.0
    assert history["median_lead_days"] == 60
    assert history["p90_lead_days"] == 120
    assert history["rejected"] == 2
    assert history["partial"] is False


def test_forecast_default_lead_and_risk(store: Store, seeded: None) -> None:
    forecast = renewal_forecast.renewal_forecast(store, "2026-06-01")
    assert forecast["lead_days"] == 120
    assert forecast["lead_basis"] == "default_no_history"
    assert forecast["partial"] is True
    entries = {row["code"]: row for row in forecast["entries"]}
    # PER1 expires 2026-12-31; start by = expiry - 150 days = 2026-08-03.
    assert entries["PER1"]["start_by"] == "2026-08-03"
    assert entries["PER1"]["days_left"] == 213
    assert entries["PER1"]["risk"] == "watch"
    # CON1 expires 2026-09-30; start by 2026-05-03, already passed.
    assert entries["CON1"]["kind"] == "trade_consent"
    assert entries["CON1"]["risk"] == "overdue_to_start"
    assert forecast["urgent"] == 1
    assert forecast["expiries_by_quarter"]["2026-Q3"] == 1
    assert forecast["expiries_by_quarter"]["2026-Q4"] == 1
    # Sorted by start-by urgency: consent first.
    assert forecast["entries"][0]["code"] == "CON1"


def test_forecast_uses_measured_lead_and_open_renewal(store: Store, seeded: None) -> None:
    _decided_renewal(store, "R1", "PER1", "2025-01-01", "2025-04-01", "rejected")  # 90 days
    renewals.create_renewal(store, ACTOR, "R2", "PER1", "2031-12-31")
    forecast = renewal_forecast.renewal_forecast(store, "2026-10-01", buffer_days=0)
    assert forecast["lead_days"] == 90
    assert forecast["lead_basis"] == "p90_of_decided_renewals"
    entries = {row["code"]: row for row in forecast["entries"]}
    assert entries["PER1"]["open_renewal"] == "R2"
    assert entries["PER1"]["open_renewal_status"] == "draft"
    # Start-by 2026-10-02 is tomorrow: start soon, not overdue.
    assert entries["PER1"]["start_by"] == "2026-10-02"
    assert entries["PER1"]["risk"] == "start_soon"
    assert entries["CON1"]["risk"] == "expired"


def test_worklist_window_and_validation(store: Store, seeded: None) -> None:
    worklist = renewal_forecast.renewal_worklist(store, "2026-06-01", within_days=90)
    assert [row["code"] for row in worklist["due"]] == ["CON1", "PER1"]
    assert worklist["not_started_count"] == 2
    narrow = renewal_forecast.renewal_worklist(store, "2026-06-01", within_days=0)
    assert [row["code"] for row in narrow["due"]] == ["CON1"]
    with pytest.raises(DomainError):
        renewal_forecast.renewal_forecast(store, "2026-06-01", lead_days=-1)
    with pytest.raises(DomainError):
        renewal_forecast.renewal_forecast(store, "2026-06-01", buffer_days=400)
    with pytest.raises(DomainError):
        renewal_forecast.renewal_worklist(store, "2026-06-01", within_days=-5)


def test_renewal_forecast_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    cli_ok(
        "permit",
        "add",
        "PER1",
        "--plant",
        "NORTH",
        "--authority",
        "Environment Agency",
        "--issued-on",
        "2021-01-01",
        "--expires-on",
        "2026-12-31",
    )
    forecast = cli_ok("permit", "renewal-forecast", "--as-of", "2026-06-01")
    assert forecast["entries"][0]["code"] == "PER1"  # type: ignore[index]
    code, worklist = cli(
        "permit", "renewal-worklist", "--as-of", "2026-09-01", "--within-days", "90"
    )
    assert code == 1
    assert worklist["not_started_count"] == 1  # type: ignore[index]
