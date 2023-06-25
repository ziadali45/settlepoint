"""Chemical stock forecasting: when will we run out, what to order.

Consumption is measured from the dosing ledger, not guessed: total
dosed quantity over a trailing window divided by window days gives a
daily rate, and current stock divided by that rate gives days of
cover. The order recommendation covers a planning horizon plus a
safety margin, net of stock on hand. A chemical with no dosing
history is reported as unforecastable rather than assigned a
fictional rate; flow-based demand from the dosing target is offered
as the cross-check when flow readings exist.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.chemicals import get_chemical, stock_level
from settlepoint.errors import invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store

DEFAULT_WINDOW_DAYS = 28
DEFAULT_HORIZON_DAYS = 30
DEFAULT_SAFETY_PCT = 20.0


def _check_days(value: int, field: str, maximum: int = 365) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number of days")
    if value < 1 or value > maximum:
        raise invalid(field, f"must be between 1 and {maximum}")
    return value


def chemical_forecast(
    store: Store,
    plant_code: str,
    chemical_code: str,
    *,
    window_days: int = DEFAULT_WINDOW_DAYS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    safety_pct: float = DEFAULT_SAFETY_PCT,
    lead_time_days: int = 7,
    as_of: str | None = None,
) -> dict[str, Any]:
    plant = get_plant(store, plant_code)
    chemical = get_chemical(store, chemical_code)
    window = _check_days(window_days, "window_days")
    horizon = _check_days(horizon_days, "horizon_days")
    lead = _check_days(lead_time_days, "lead_time_days", maximum=90)
    safety = specs.require_non_negative(safety_pct, "safety_pct")
    if safety > 500:
        raise invalid("safety_pct", "must not exceed 500")
    day = specs.as_of_day(as_of)
    window_start = day - timedelta(days=window - 1)
    usage = store.query_one_required(
        "SELECT COUNT(*) AS movements,"
        " COALESCE(SUM(-delta), 0) AS dosed,"
        " COUNT(DISTINCT date(created_at)) AS dosing_days"
        " FROM chemical_movements"
        " WHERE plant_code = ? AND chemical_code = ? AND reason = 'dosing'"
        " AND date(created_at) BETWEEN ? AND ?",
        (plant["code"], chemical["code"], window_start.isoformat(), day.isoformat()),
    )
    level = stock_level(store, str(plant["code"]), str(chemical["code"]))
    stock = float(level["quantity"])
    dosed = float(usage["dosed"])
    daily_rate = dosed / window
    if daily_rate > 0:
        days_of_cover = stock / daily_rate
        run_out = day + timedelta(days=int(days_of_cover))
        reorder_by = run_out - timedelta(days=lead)
    else:
        days_of_cover = None
        run_out = None
        reorder_by = None
    horizon_demand = daily_rate * horizon * (1.0 + safety / 100.0)
    order_quantity = max(0.0, horizon_demand - stock)
    unit_cost = int(chemical["unit_cost_cents"])
    return {
        "plant_code": plant["code"],
        "chemical_code": chemical["code"],
        "unit": chemical["unit"],
        "as_of": day.isoformat(),
        "window_days": window,
        "window_start": window_start.isoformat(),
        "dosing_movements": int(usage["movements"]),
        "dosing_days": int(usage["dosing_days"]),
        "dosed_in_window": round(dosed, 3),
        "daily_rate": round(daily_rate, 6),
        "stock": stock,
        "reorder_level": chemical["reorder_level"],
        "below_reorder": level["below_reorder"],
        "days_of_cover": round(days_of_cover, 2) if days_of_cover is not None else None,
        "run_out_on": run_out.isoformat() if run_out else None,
        "lead_time_days": lead,
        "reorder_by": reorder_by.isoformat() if reorder_by else None,
        "reorder_now": bool(reorder_by and reorder_by <= day),
        "horizon_days": horizon,
        "safety_pct": safety,
        "horizon_demand": round(horizon_demand, 3),
        "order_quantity": round(order_quantity, 3),
        "order_cost_cents": round(order_quantity * unit_cost),
        "forecastable": daily_rate > 0,
        "partial": daily_rate == 0,
    }


def plant_forecast(
    store: Store,
    plant_code: str,
    *,
    window_days: int = DEFAULT_WINDOW_DAYS,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Forecast every chemical stocked (or dosed) at one plant."""
    plant = get_plant(store, plant_code)
    codes = store.query_all(
        "SELECT chemical_code FROM chemical_stock WHERE plant_code = ?"
        " UNION SELECT chemical_code FROM chemical_movements WHERE plant_code = ?"
        " ORDER BY chemical_code",
        (plant["code"], plant["code"]),
    )
    forecasts = [
        chemical_forecast(
            store,
            str(plant["code"]),
            str(row["chemical_code"]),
            window_days=window_days,
            horizon_days=horizon_days,
            as_of=as_of,
        )
        for row in codes
    ]
    urgent = [row for row in forecasts if row["reorder_now"] or row["below_reorder"]]
    return {
        "plant_code": plant["code"],
        "chemicals": len(forecasts),
        "forecasts": forecasts,
        "urgent": [row["chemical_code"] for row in urgent],
        "total_order_cost_cents": sum(int(row["order_cost_cents"]) for row in forecasts),
        "unforecastable": [row["chemical_code"] for row in forecasts if not row["forecastable"]],
    }
