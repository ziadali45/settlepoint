"""Permit forecasting: trend, breach date, scenarios, watchlist."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from settlepoint import compliance, permit_forecast, permit_watchlist
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def permitted(store: Store, plant: dict[str, object]) -> Store:
    compliance.create_permit(
        store, ACTOR, "PER1", "NORTH", "Environment Agency", "2026-01-01", "2030-12-31"
    )
    compliance.add_permit_limit(store, ACTOR, "PER1", "bod5", 25.0, "mg/L", "daily")
    compliance.add_permit_limit(store, ACTOR, "PER1", "cod", 125.0, "mg/L", "daily")
    return store


def seed_rising_bod(store: Store) -> None:
    """Weekly effluent BOD5 rising 10 -> 19 mg/L over nine weeks."""
    start = date(2026, 1, 1)
    for index in range(10):
        day = start + timedelta(days=7 * index)
        code = f"B{index}"
        compliance.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T08:00:00Z", "sam"
        )
        compliance.add_result(store, ACTOR, code, "bod5", 10.0 + index, "mg/L")


def test_forecast_projects_breach_date(permitted: Store) -> None:
    seed_rising_bod(permitted)
    forecast = permit_forecast.forecast_permit(
        permitted, "PER1", "bod5", as_of="2026-03-05", horizon_days=90
    )
    assert forecast["buckets"] == 10
    assert forecast["results_used"] == 10
    assert forecast["slope_per_day"] == pytest.approx(1 / 7, abs=1e-6)
    assert forecast["projected_value"] == pytest.approx(19.0)
    assert forecast["projected_horizon_value"] == pytest.approx(31.8571, abs=0.001)
    assert forecast["headroom_pct"] == pytest.approx(24.0)
    assert forecast["breach_date"] == "2026-04-16"
    assert forecast["days_to_breach"] == pytest.approx(42.0)
    assert forecast["breach_probability_pct"] == pytest.approx(100.0)
    assert forecast["risk_band"] == "medium"
    assert forecast["data_quality"] == "good"
    assert forecast["partial"] is False


def test_scenario_scales_projection_and_sizes_reduction(permitted: Store) -> None:
    seed_rising_bod(permitted)
    scenario = permit_forecast.forecast_scenario(
        permitted, "PER1", "bod5", 20.0, as_of="2026-03-05", horizon_days=90
    )
    assert scenario["scenario"]["projected_value"] == pytest.approx(15.2)
    assert scenario["scenario"]["projected_horizon_value"] == pytest.approx(25.4857, abs=0.001)
    assert scenario["required_reduction_pct"] == pytest.approx(21.53, abs=0.05)
    with pytest.raises(DomainError):
        permit_forecast.forecast_scenario(permitted, "PER1", "bod5", 95.0, as_of="2026-03-05")


def test_thin_data_is_partial_and_unknown(permitted: Store) -> None:
    forecast = permit_forecast.forecast_permit(permitted, "PER1", "cod", as_of="2026-03-05")
    assert forecast["risk_band"] == "unknown"
    assert forecast["data_quality"] == "poor"
    assert forecast["partial"] is True
    with pytest.raises(DomainError) as exc:
        permit_forecast.forecast_permit(permitted, "PER1", "tss", as_of="2026-03-05")
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError):
        permit_forecast.forecast_permit(permitted, "PER1", "bod5", lookback_days=3)


def test_monthly_buckets_average_within_month() -> None:
    rows = [
        {"sampled_at": "2026-01-05T08:00:00Z", "value": 10.0, "sample_code": "A"},
        {"sampled_at": "2026-01-20T08:00:00Z", "value": 14.0, "sample_code": "B"},
        {"sampled_at": "2026-02-03T08:00:00Z", "value": 18.0, "sample_code": "C"},
    ]
    buckets = permit_forecast.bucket_results(rows, "monthly")
    assert buckets == [(date(2026, 1, 1), 12.0, 2), (date(2026, 2, 1), 18.0, 1)]
    instant = permit_forecast.bucket_results(rows, "instant")
    assert [value for _, value, _ in instant] == [10.0, 14.0, 18.0]


def test_watchlist_ranks_riskiest_first(permitted: Store) -> None:
    seed_rising_bod(permitted)
    watchlist = permit_watchlist.permit_watchlist(permitted, as_of="2026-03-05")
    assert [entry["parameter"] for entry in watchlist["entries"]] == ["bod5", "cod"]
    assert watchlist["entries"][0]["risk_band"] == "medium"
    assert watchlist["entries"][1]["risk_band"] == "unknown"
    assert watchlist["risk_counts"]["medium"] == 1
    assert watchlist["risk_counts"]["unknown"] == 1
    assert watchlist["partial"] is True
    only_north = permit_watchlist.permit_watchlist(
        permitted, plant_code="NORTH", as_of="2026-03-05"
    )
    assert len(only_north["entries"]) == 2


def test_snapshot_freezes_forecast_and_assumptions(permitted: Store) -> None:
    seed_rising_bod(permitted)
    snapshot = permit_watchlist.add_snapshot(
        permitted,
        ACTOR,
        "SNAP1",
        "PER1",
        "bod5",
        as_of="2026-03-05",
        load_reduction_pct=20.0,
        note="after trade-effluent review",
    )
    assert snapshot["projected_value"] == pytest.approx(15.2)
    assert snapshot["load_reduction_pct"] == pytest.approx(20.0)
    assert snapshot["results_used"] == 10
    assert snapshot["note"] == "after trade-effluent review"
    listed = permit_watchlist.list_snapshots(permitted, "PER1", "bod5")
    assert [row["code"] for row in listed] == ["SNAP1"]
    with pytest.raises(DomainError) as exc:
        permit_watchlist.add_snapshot(permitted, ACTOR, "SNAP1", "PER1", "bod5")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        permit_watchlist.add_snapshot(permitted, None, "SNAP2", "PER1", "bod5")
    assert exc.value.code == "actor_required"
