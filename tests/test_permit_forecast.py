"""Permit forecasting: trend, breach date, scenarios, watchlist."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from settlepoint import compliance, compliance_samples, permit_forecast, permit_watchlist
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
        compliance_samples.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T08:00:00Z", "sam"
        )
        compliance_samples.add_result(store, ACTOR, code, "bod5", 10.0 + index, "mg/L")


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


def _weekly(values: list[float]) -> list[tuple[date, float, int]]:
    start = date(2026, 1, 1)
    return [(start + timedelta(days=7 * i), value, 1) for i, value in enumerate(values)]


def test_risk_bands_breached_high_and_low() -> None:
    breached = permit_forecast.assess_series(
        _weekly([20.0, 22.0, 24.0, 26.0]), 25.0, date(2026, 1, 22), 90
    )
    assert breached["risk_band"] == "breached"
    assert breached["headroom_pct"] == pytest.approx(-4.0)
    high = permit_forecast.assess_series(
        _weekly([20.0, 21.0, 22.0, 23.0]), 25.0, date(2026, 1, 22), 90
    )
    assert high["risk_band"] == "high"
    assert high["days_to_breach"] == pytest.approx(14.0)
    assert high["data_quality"] == "fair"
    low = permit_forecast.assess_series(
        _weekly([10.0, 10.0, 10.0, 10.0, 10.0]), 25.0, date(2026, 1, 29), 90
    )
    assert low["risk_band"] == "low"
    assert low["breach_date"] is None
    assert low["breach_probability_pct"] == pytest.approx(0.0)
    assert low["headroom_pct"] == pytest.approx(60.0)


def test_noisy_series_probability_and_weekly_buckets() -> None:
    noisy = permit_forecast.assess_series(
        _weekly([18.0, 22.0, 19.0, 23.0, 20.0, 24.0]), 25.0, date(2026, 2, 5), 30
    )
    assert noisy["residual_sd"] > 0
    assert 0.0 < noisy["breach_probability_pct"] < 100.0
    rows = [
        {"sampled_at": "2026-01-05T08:00:00Z", "value": 10.0, "sample_code": "A"},
        {"sampled_at": "2026-01-07T08:00:00Z", "value": 14.0, "sample_code": "B"},
    ]
    # 2026-01-05 is a Monday, so both results share one weekly bucket.
    assert permit_forecast.bucket_results(rows, "weekly") == [(date(2026, 1, 5), 12.0, 2)]


def test_inactive_expired_permit_is_flagged(permitted: Store) -> None:
    seed_rising_bod(permitted)
    compliance.set_permit_status(permitted, ACTOR, "PER1", "suspended")
    forecast = permit_forecast.forecast_permit(
        permitted, "PER1", "bod5", as_of="2031-02-01", lookback_days=1095
    )
    assert forecast["flags"] == ["permit_not_active", "permit_expired_at_as_of"]
    assert forecast["partial"] is True
    with pytest.raises(DomainError):
        permit_forecast.forecast_permit(permitted, "PER1", "bod5", horizon_days=0)
