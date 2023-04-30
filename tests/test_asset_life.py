"""Asset depreciation, remaining life and replacement forecast."""

from __future__ import annotations

import pytest

from settlepoint import asset_life, assets
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _asset(store: Store, code: str = "PUMP1", installed: str = "2020-01-01") -> None:
    assets.create_asset(store, ACTOR, code, "NORTH", "Inlet pump", "pump", installed_on=installed)


def test_depreciation_straight_line(store: Store, plant: dict[str, object]) -> None:
    _asset(store)
    result = asset_life.set_asset_financials(
        store,
        ACTOR,
        "PUMP1",
        1_000_000,
        10.0,
        residual_value_cents=100_000,
        replacement_cost_cents=1_200_000,
    )
    assert result["financials_recorded"] is True
    at_five = asset_life.asset_depreciation(store, "PUMP1", as_of="2025-01-01")
    assert at_five["age_years"] == 5.0
    assert at_five["remaining_life_years"] == 5.0
    assert at_five["annual_depreciation_cents"] == 90_000
    # 1,827 days is 5.002 years at 365.25 days/year, so book value is
    # a fraction below the exact half-life figure.
    assert at_five["book_value_cents"] == 549_815
    assert at_five["past_end_of_life"] is False
    at_end = asset_life.asset_depreciation(store, "PUMP1", as_of="2031-01-01")
    assert at_end["book_value_cents"] == 100_000
    assert at_end["remaining_life_years"] == 0.0
    assert at_end["past_end_of_life"] is True


def test_depreciation_without_financials_is_plain(store: Store, plant: dict[str, object]) -> None:
    _asset(store)
    result = asset_life.asset_depreciation(store, "PUMP1", as_of="2025-01-01")
    assert result["financials_recorded"] is False
    assert result["book_value_cents"] is None


def test_financials_validation(store: Store, plant: dict[str, object]) -> None:
    _asset(store)
    with pytest.raises(DomainError):
        asset_life.set_asset_financials(store, ACTOR, "PUMP1", 100, 10.0, residual_value_cents=200)
    with pytest.raises(DomainError):
        asset_life.set_asset_financials(store, ACTOR, "PUMP1", -5, 10.0)
    assets.create_asset(store, ACTOR, "PUMP2", "NORTH", "Spare pump", "pump")
    with pytest.raises(DomainError) as exc:
        asset_life.set_asset_financials(store, ACTOR, "PUMP2", 100, 10.0)
    assert exc.value.code == "invalid_input"


def test_replacement_forecast_buckets_and_overdue(store: Store, plant: dict[str, object]) -> None:
    _asset(store, "OLD1", "2010-01-01")
    asset_life.set_asset_financials(
        store, ACTOR, "OLD1", 500_000, 10.0, replacement_cost_cents=600_000
    )
    _asset(store, "MID1", "2020-01-01")
    asset_life.set_asset_financials(
        store, ACTOR, "MID1", 800_000, 10.0, replacement_cost_cents=900_000
    )
    _asset(store, "NEW1", "2025-01-01")
    result = asset_life.replacement_forecast(store, "NORTH", horizon_years=10, as_of="2026-01-01")
    assert result["overdue_count"] == 1
    assert result["overdue"][0]["asset_code"] == "OLD1"
    assert result["overdue_cost_cents"] == 600_000
    # 2020-01-01 + 10 years at 365.25 days/year ends 2029-12-31.
    assert result["by_year"] == [{"year": 2029, "assets": 1, "replacement_cost_cents": 900_000}]
    assert result["forecast_total_cents"] == 900_000
    assert result["unknown_financials"] == 1
    with pytest.raises(DomainError):
        asset_life.replacement_forecast(store, "NORTH", horizon_years=0)
