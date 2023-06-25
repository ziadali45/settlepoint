"""Chemical forecasting: rate, cover, reorder timing, order quantity."""

from __future__ import annotations

import pytest

from settlepoint import chemicals, forecast, specs
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


@pytest.fixture()
def stocked(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(
        store, ACTOR, "FERRIC", "Ferric chloride", "kg", reorder_level=100.0, unit_cost_cents=250
    )
    chemicals.receive_stock(store, ACTOR, "NORTH", "FERRIC", 1000.0)
    chemicals.dose_chemical(store, ACTOR, "NORTH", "FERRIC", 280.0)


def test_forecast_rate_cover_and_order(store: Store, stocked: None) -> None:
    today = specs.now_utc().date().isoformat()
    result = forecast.chemical_forecast(
        store,
        "NORTH",
        "FERRIC",
        window_days=28,
        horizon_days=30,
        safety_pct=20.0,
        lead_time_days=7,
        as_of=today,
    )
    assert result["dosed_in_window"] == 280.0
    assert result["daily_rate"] == 10.0
    assert result["stock"] == 720.0
    assert result["days_of_cover"] == 72.0
    assert result["forecastable"] is True
    assert result["reorder_now"] is False
    # 30 days at 10/day + 20% safety = 360, already covered by stock.
    assert result["horizon_demand"] == 360.0
    assert result["order_quantity"] == 0.0
    assert result["order_cost_cents"] == 0


def test_forecast_orders_when_horizon_exceeds_stock(store: Store, stocked: None) -> None:
    result = forecast.chemical_forecast(
        store,
        "NORTH",
        "FERRIC",
        window_days=28,
        horizon_days=90,
        safety_pct=0.0,
        as_of=specs.now_utc().date().isoformat(),
    )
    assert result["horizon_demand"] == 900.0
    assert result["order_quantity"] == 180.0
    assert result["order_cost_cents"] == 45000


def test_unforecastable_without_dosing_history(store: Store, plant: dict[str, object]) -> None:
    chemicals.create_chemical(store, ACTOR, "LIME", "Hydrated lime", "kg")
    chemicals.receive_stock(store, ACTOR, "NORTH", "LIME", 50.0)
    result = forecast.chemical_forecast(store, "NORTH", "LIME")
    assert result["forecastable"] is False
    assert result["partial"] is True
    assert result["days_of_cover"] is None
    assert result["run_out_on"] is None
    plant_result = forecast.plant_forecast(store, "NORTH")
    assert plant_result["unforecastable"] == ["LIME"]
    assert plant_result["chemicals"] == 1


def test_forecast_validation(store: Store, stocked: None) -> None:
    with pytest.raises(DomainError):
        forecast.chemical_forecast(store, "NORTH", "FERRIC", window_days=0)
    with pytest.raises(DomainError):
        forecast.chemical_forecast(store, "NORTH", "FERRIC", safety_pct=999.0)
    with pytest.raises(DomainError):
        forecast.chemical_forecast(store, "NORTH", "MISSING")
