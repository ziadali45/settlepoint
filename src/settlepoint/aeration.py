"""Blower and aeration optimisation checks.

Aeration is typically half a works' electricity bill, and the
cheapest kilowatt-hour is the one not blown into an already
oxygen-rich lane. This module compares dissolved-oxygen sensor
readings against a target band, estimates the energy wasted by
over-aeration, and flags under-aeration that risks consent
compliance. The savings model is deliberately simple and stated in
the output: aeration is an assumed share of electricity, and each
mg/L of mean excess DO above target wastes a stated percentage of
aeration energy, capped so the estimate stays credible.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store

DEFAULT_TARGET_LOW_MG_L = 1.5
DEFAULT_TARGET_HIGH_MG_L = 2.5
DEFAULT_AERATION_SHARE_PCT = 55.0
# Percent of aeration energy wasted per mg/L of mean excess DO.
WASTE_PCT_PER_MG_L = 10.0
MAX_WASTE_PCT = 40.0


def _validate_band(target_low: float, target_high: float, aeration_share_pct: float) -> None:
    if target_low < 0 or target_high <= target_low or target_high > 20:
        raise invalid("target band", "must satisfy 0 <= low < high <= 20 mg/L")
    if aeration_share_pct <= 0 or aeration_share_pct > 100:
        raise invalid("aeration_share_pct", "must be between 0 and 100")


def _do_sensors(store: Store, plant_code: str) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT code, name, status FROM sensors"
        " WHERE plant_code = ? AND parameter = 'dissolved_oxygen' AND status = 'active'"
        " ORDER BY code",
        (plant_code,),
    )


def _lane_stats(
    store: Store,
    sensor_code: str,
    since: str | None,
    until: str | None,
    target_low: float,
    target_high: float,
) -> dict[str, Any]:
    row = store.query_one_required(
        "SELECT COUNT(*) AS readings, AVG(value) AS mean_do,"
        " MIN(value) AS min_do, MAX(value) AS max_do,"
        " SUM(CASE WHEN value > ? THEN 1 ELSE 0 END) AS over,"
        " SUM(CASE WHEN value < ? THEN 1 ELSE 0 END) AS under"
        " FROM sensor_readings WHERE sensor_code = ? AND quality != 'bad'"
        " AND (? IS NULL OR date(recorded_at) >= ?)"
        " AND (? IS NULL OR date(recorded_at) <= ?)",
        (target_high, target_low, sensor_code, *specs.optional_date_range(since, until)),
    )
    readings = int(row["readings"])
    return {
        "readings": readings,
        "mean_do_mg_l": round(float(row["mean_do"]), 3) if readings else None,
        "min_do_mg_l": float(row["min_do"]) if readings else None,
        "max_do_mg_l": float(row["max_do"]) if readings else None,
        "over_aerated_pct": round(100.0 * int(row["over"] or 0) / readings, 1)
        if readings
        else None,
        "under_aerated_pct": round(100.0 * int(row["under"] or 0) / readings, 1)
        if readings
        else None,
    }


def _electricity_kwh(store: Store, plant_code: str, since: str | None, until: str | None) -> float:
    row = store.query_one_required(
        "SELECT COALESCE(SUM(r.consumption), 0) AS kwh"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE m.plant_code = ? AND m.kind = 'electricity'"
        " AND (? IS NULL OR r.reading_date >= ?) AND (? IS NULL OR r.reading_date <= ?)",
        (plant_code, *specs.optional_date_range(since, until)),
    )
    return float(row["kwh"])
