"""Membrane reporting: summaries, fouling outlook and capacity.

Trains, readings and cleans live in ``membrane``; this module only reads them back.
"""

from __future__ import annotations

from typing import Any

from settlepoint import membrane, plants, ranking, specs
from settlepoint.store import Store


def train_summary(
    store: Store, train_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Production, recovery, permeability and problem days."""
    train = membrane.get_train(store, train_code)
    days = membrane.list_readings(store, str(train["code"]), since, until)
    permeabilities = [
        float(day["permeability_lmh_per_kpa"])
        for day in days
        if day["permeability_lmh_per_kpa"] is not None
    ]
    return {
        "train_code": train["code"],
        "plant_code": train["plant_code"],
        "status": train["status"],
        "days": len(days),
        "permeate_m3": ranking.total(days, "permeate_m3", 1),
        "mean_flux_lmh": ranking.mean(ranking.field_values(days, "flux_lmh"), 2),
        "mean_permeability": ranking.mean(permeabilities, 4),
        "latest_permeability": permeabilities[0] if permeabilities else None,
        "mean_recovery_pct": ranking.mean(
            [float(day["recovery_pct"]) for day in days if day["recovery_pct"] is not None], 1
        ),
        "tmp_breach_days": ranking.problem_days(days, "tmp_above_limit"),
        "turbidity_days": ranking.problem_days(days, "permeate_turbidity_high"),
        "cleans": len(membrane.list_cleans(store, str(train["code"]))),
        "partial": not days,
    }


def fouling_forecast(store: Store, train_code: str, clean_threshold: float) -> dict[str, Any]:
    """Project when permeability reaches the cleaning threshold.

    Linear fit over readings since the last clean (or all
    readings when never cleaned); the method and window are
    named so the projection is not mistaken for a guarantee.
    """
    threshold = specs.require_positive(clean_threshold, "clean_threshold")
    train = membrane.get_train(store, train_code)
    cleans = membrane.list_cleans(store, str(train["code"]))
    since = str(cleans[0]["cleaned_on"]) if cleans else None
    days = list(reversed(membrane.list_readings(store, str(train["code"]), since)))
    points = [
        (specs.parse_date(str(day["read_on"]), "read_on"), float(day["permeability_lmh_per_kpa"]))
        for day in days
        if day["permeability_lmh_per_kpa"] is not None
    ]
    if len(points) < 2:
        return {
            "train_code": train["code"],
            "readings_used": len(points),
            "fouling_rate_per_day": None,
            "days_to_threshold": None,
            "partial": True,
        }
    first_day, first_value = points[0]
    last_day, last_value = points[-1]
    span = max((last_day - first_day).days, 1)
    rate = (last_value - first_value) / span
    days_to = None
    if rate < 0 and last_value > threshold:
        days_to = round((last_value - threshold) / abs(rate), 1)
    return {
        "train_code": train["code"],
        "since_last_clean": since,
        "readings_used": len(points),
        "current_permeability": round(last_value, 4),
        "clean_threshold": threshold,
        "fouling_rate_per_day": round(rate, 6),
        "days_to_threshold": days_to,
        "already_below_threshold": last_value <= threshold,
        "method": "linear permeability trend since last clean",
        "partial": False,
    }


def compare_trains(store: Store, plant_code: str) -> dict[str, Any]:
    """Rank a plant's trains by latest permeability."""
    plant = plants.get_plant(store, plant_code)
    summaries = [
        train_summary(store, str(train["code"]))
        for train in membrane.list_trains(store, str(plant["code"]))
    ]
    ranked = sorted(
        summaries,
        key=lambda summary: (
            summary["latest_permeability"] is None,
            -(summary["latest_permeability"] or 0.0),
            str(summary["train_code"]),
        ),
    )
    return {
        "plant_code": plant["code"],
        "trains": ranked,
        "best_permeability": ranked[0]["train_code"]
        if ranked and ranked[0]["latest_permeability"] is not None
        else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def capacity_check(store: Store, plant_code: str, required_m3d: float) -> dict[str, Any]:
    """Design capacity of in-service trains against a requirement."""
    required = specs.require_non_negative(required_m3d, "required_m3d")
    plant = plants.get_plant(store, plant_code)
    trains = [
        train
        for train in membrane.list_trains(store, str(plant["code"]))
        if train["status"] == "in_service"
    ]
    capacity = sum(
        float(train["membrane_area_m2"]) * float(train["design_flux_lmh"]) * 24.0 / 1000.0
        for train in trains
    )
    return {
        "plant_code": plant["code"],
        "in_service_trains": len(trains),
        "design_capacity_m3d": round(capacity, 1),
        "required_m3d": required,
        "headroom_m3d": round(capacity - required, 1),
        "covers_requirement": capacity >= required,
        "partial": not trains,
    }
