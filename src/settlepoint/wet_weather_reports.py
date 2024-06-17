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

from settlepoint import plants, ranking, specs, storm_tanks, wet_weather
from settlepoint.errors import invalid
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


_RISK_ORDER = {"urgent_drawdown": 0, "drawdown": 1, "monitor": 2, "none": 3, "unknown": 4}


def readiness_watchlist(store: Store) -> dict[str, Any]:
    """Every plant ranked by live-forecast risk, gaps named."""
    entries: list[dict[str, Any]] = []
    for plant in plants.list_plants(store):
        code = str(plant["code"])
        profile = store.query_one(
            "SELECT * FROM wet_weather_profiles WHERE plant_code = ?", (code,)
        )
        live = store.query_one(
            "SELECT * FROM wet_weather_forecasts WHERE plant_code = ? AND status = 'issued'"
            " ORDER BY starts_at DESC, code DESC LIMIT 1",
            (code,),
        )
        storage = storm_tanks.readiness(store, code)
        if profile is None or live is None:
            entries.append(
                {
                    "plant_code": code,
                    "risk": "unknown",
                    "reason": "no_profile" if profile is None else "no_live_forecast",
                    "storage_available_m3": storage["available_m3"],
                    "partial": True,
                }
            )
            continue
        entries.append(
            {
                "plant_code": code,
                "risk": live["recommendation"],
                "forecast_code": live["code"],
                "starts_at": live["starts_at"],
                "predicted_peak_m3h": live["predicted_peak_m3h"],
                "pass_forward_m3h": profile["pass_forward_m3h"],
                "excess_m3": live["excess_m3"],
                "storage_available_m3": storage["available_m3"],
                "storage_headroom_m3": round(
                    float(storage["available_m3"]) - float(live["excess_m3"]), 1
                ),
                "overdue_emptying": len(storage["overdue_emptying"]),
                "partial": bool(storage["partial"]),
            }
        )
    entries.sort(key=lambda row: (_RISK_ORDER[str(row["risk"])], row["plant_code"]))
    return {
        "plants": entries,
        "at_risk": sum(1 for row in entries if row["risk"] in ("drawdown", "urgent_drawdown")),
        "partial": any(row["partial"] for row in entries) or not entries,
    }


def drawdown_plan(
    store: Store, plant_code: str, forecast_code: str | None = None
) -> dict[str, Any]:
    """Pre-emptive emptying to cover a forecast's excess volume."""
    profile = wet_weather.profile_for_plant(store, plant_code)
    if forecast_code:
        forecast = wet_weather.get_forecast(store, forecast_code)
        if forecast["plant_code"] != profile["plant_code"]:
            raise invalid("forecast", "belongs to a different plant")
    else:
        live = wet_weather.list_forecasts(store, str(profile["plant_code"]), "issued")
        if not live:
            raise invalid("forecast", "no live forecast for the plant; issue one first")
        forecast = live[0]
    storage = storm_tanks.readiness(store, str(profile["plant_code"]))
    needed = max(0.0, float(forecast["excess_m3"]) - float(storage["available_m3"]))
    tanks = [
        tank
        for tank in storm_tanks.list_tanks(store, str(profile["plant_code"]))
        if tank["status"] == "in_service" and float(tank["current_level_m3"]) > 0
    ]
    held = sum(float(tank["current_level_m3"]) for tank in tanks)
    lead = float(forecast["lead_hours"])
    steps = []
    for tank in tanks:
        share = needed * float(tank["current_level_m3"]) / held if held else 0.0
        volume = min(share, float(tank["current_level_m3"]))
        rate = float(tank["max_emptying_rate_m3h"])
        steps.append(
            {
                "tank_code": tank["code"],
                "level_m3": tank["current_level_m3"],
                "drawdown_m3": round(volume, 1),
                "rate_m3h": rate,
                "hours": round(volume / rate, 2) if volume else 0.0,
                "required_rate_m3h": round(volume / lead, 1) if lead > 0 else None,
                "feasible_in_lead": bool(lead > 0 and volume / rate <= lead),
            }
        )
    planned = round(sum(step["drawdown_m3"] for step in steps), 1)
    return {
        "plant_code": profile["plant_code"],
        "forecast_code": forecast["code"],
        "recommendation": forecast["recommendation"],
        "excess_m3": forecast["excess_m3"],
        "storage_available_m3": storage["available_m3"],
        "drawdown_needed_m3": round(needed, 1),
        "drawdown_planned_m3": planned,
        "shortfall_m3": round(max(0.0, needed - planned), 1),
        "lead_hours": lead,
        "tanks": steps,
        "partial": bool(storage["partial"]) or planned < round(needed, 1),
    }


def plant_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Forecasts, verified error, spills and peak recorded flow."""
    plant = plants.get_plant(store, plant_code)
    code = str(plant["code"])
    forecasts = store.query_all(
        "SELECT status, COUNT(*) AS n, MAX(predicted_peak_m3h) AS peak"
        " FROM wet_weather_forecasts WHERE plant_code = ?"
        " AND (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)"
        " GROUP BY status",
        (code, *specs.optional_date_range(since, until)),
    )
    spills = store.query_one_required(
        "SELECT COUNT(*) AS n, COALESCE(SUM(e.volume_m3), 0) AS volume"
        " FROM storm_tank_events e JOIN storm_tanks t ON t.code = e.tank_code"
        " WHERE t.plant_code = ? AND e.kind = 'spill'"
        " AND (? IS NULL OR date(e.started_at) >= ?)"
        " AND (? IS NULL OR date(e.started_at) <= ?)",
        (code, *specs.optional_date_range(since, until)),
    )
    flow = store.query_one_required(
        "SELECT COUNT(*) AS days, MAX(flow_m3) AS peak_day_m3, MAX(rainfall_mm) AS peak_rain_mm"
        " FROM flow_readings WHERE plant_code = ?"
        " AND (? IS NULL OR reading_date >= ?) AND (? IS NULL OR reading_date <= ?)",
        (code, *specs.optional_date_range(since, until)),
    )
    return {
        "plant_code": code,
        "forecasts_by_status": {str(row["status"]): int(row["n"]) for row in forecasts},
        "max_predicted_peak_m3h": max(
            (float(row["peak"]) for row in forecasts if row["peak"] is not None), default=None
        ),
        "accuracy": forecast_accuracy(store, code, since, until),
        "spills": int(spills["n"]),
        "spilled_m3": round(float(spills["volume"]), 1),
        "flow_days": int(flow["days"]),
        "peak_flow_day_m3": flow["peak_day_m3"],
        "peak_rainfall_mm": flow["peak_rain_mm"],
        "partial": not forecasts or not int(flow["days"]),
    }
