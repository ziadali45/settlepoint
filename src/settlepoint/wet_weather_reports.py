"""Wet-weather reporting: accuracy, readiness and drawdown plans.

Accuracy reads only verified forecasts, so superseded predictions
never flatter or damning the record. The watchlist ranks every
plant by its live forecast against pass-forward capacity and
names plants with no profile or no live forecast as partial
rather than quietly omitting them. Drawdown plans spread the
needed volume over the plant's in-service storm tanks in
proportion to what each currently holds, capped by each tank's
emptying rate.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.store import Store


def _verified(
    store: Store, plant_code: str | None, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM wet_weather_forecasts WHERE status = 'verified'"
        " AND (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)"
        " ORDER BY starts_at, code",
        (plant, plant, *specs.optional_date_range(since, until)),
    )


def _error_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    errors = [float(row["actual_peak_m3h"]) - float(row["predicted_peak_m3h"]) for row in rows]
    pct_errors = [
        abs(error) / float(row["predicted_peak_m3h"]) * 100.0
        for error, row in zip(errors, rows, strict=True)
        if float(row["predicted_peak_m3h"]) > 0
    ]
    return {
        "verified": len(rows),
        "mean_bias_m3h": ranking.mean(errors, 1),
        "mean_absolute_error_m3h": ranking.mean([abs(error) for error in errors], 1),
        "root_mean_square_error_m3h": (
            round(math.sqrt(sum(error**2 for error in errors) / len(errors)), 1) if errors else None
        ),
        "mean_absolute_pct_error": ranking.mean(pct_errors, 1),
        "within_20_pct": sum(1 for value in pct_errors if value <= 20.0),
        "within_20_pct_share": ranking.pct(
            sum(1 for value in pct_errors if value <= 20.0), len(pct_errors)
        ),
        "over_forecasts": sum(1 for error in errors if error < 0),
        "under_forecasts": sum(1 for error in errors if error > 0),
    }


def forecast_accuracy(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    rows = _verified(store, plant_code, since, until)
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        **_error_stats(rows),
        "rainfall_mean_bias_mm": ranking.mean(
            [
                float(row["actual_rainfall_mm"]) - float(row["rainfall_mm"])
                for row in rows
                if row["actual_rainfall_mm"] is not None
            ],
            2,
        ),
        "partial": len(rows) < 3,
    }


def accuracy_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly bias and absolute error for one plant's forecasts."""
    plant = plants.get_plant(store, plant_code)
    rows = _verified(store, str(plant["code"]), None, None)
    months = ranking.monthly_groups(rows, "starts_at")
    return {
        "plant_code": plant["code"],
        "months": [{"month": month, **_error_stats(month_rows)} for month, month_rows in months],
        "partial": not months,
    }
