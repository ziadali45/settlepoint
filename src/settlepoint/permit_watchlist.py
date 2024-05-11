"""Cross-plant permit watchlist and stored forecast snapshots.

The watchlist answers "which limit breaches first" across every
active permit from two set-based queries (limits, then effluent
results in the window) grouped in Python, rather than one forecast
query per limit. Snapshots freeze a forecast with its assumptions
so a later review can see what was predicted, from what data, and
whether the plant acted on it.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import permit_forecast, specs
from settlepoint.store import Store

Row = dict[str, Any]


def permit_watchlist(
    store: Store,
    plant_code: str | None = None,
    lookback_days: int = 90,
    horizon_days: int = 90,
    as_of: str | None = None,
) -> Row:
    """Every active permit limit ranked by breach risk, worst first."""
    lookback_days, horizon_days = permit_forecast.check_windows(lookback_days, horizon_days)
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    limits = store.query_all(
        "SELECT p.code AS permit_code, p.plant_code, l.parameter, l.limit_value,"
        " l.unit, l.averaging FROM permits p"
        " JOIN permit_limits l ON l.permit_code = p.code"
        " WHERE p.status = 'active' AND (? IS NULL OR p.plant_code = ?)"
        " ORDER BY p.plant_code, p.code, l.parameter, l.averaging",
        (plant, plant),
    )
    start = (day - timedelta(days=lookback_days)).isoformat()
    results = store.query_all(
        "SELECT s.plant_code, s.code AS sample_code, s.sampled_at, r.parameter,"
        " r.unit, r.value FROM samples s"
        " JOIN lab_results r ON r.sample_code = s.code"
        " WHERE s.point = 'effluent' AND (? IS NULL OR s.plant_code = ?)"
        " AND date(s.sampled_at) > ? AND date(s.sampled_at) <= ?"
        " ORDER BY s.sampled_at, s.code",
        (plant, plant, start, day.isoformat()),
    )
    grouped: dict[tuple[str, str, str], list[Row]] = {}
    for row in results:
        key = (str(row["plant_code"]), str(row["parameter"]), str(row["unit"]))
        grouped.setdefault(key, []).append(row)
    entries: list[Row] = []
    for limit_row in limits:
        key = (str(limit_row["plant_code"]), str(limit_row["parameter"]), str(limit_row["unit"]))
        buckets = permit_forecast.bucket_results(grouped.get(key, []), str(limit_row["averaging"]))
        assessed = permit_forecast.assess_series(
            buckets, float(limit_row["limit_value"]), day, horizon_days
        )
        entries.append(
            {
                "permit_code": limit_row["permit_code"],
                "plant_code": limit_row["plant_code"],
                "parameter": limit_row["parameter"],
                "averaging": limit_row["averaging"],
                "limit_value": float(limit_row["limit_value"]),
                "unit": limit_row["unit"],
                **assessed,
            }
        )
    entries.sort(
        key=lambda entry: (
            permit_forecast.RISK_ORDER[str(entry["risk_band"])],
            entry["days_to_breach"] is None,
            float(entry["days_to_breach"]) if entry["days_to_breach"] is not None else 0.0,
            str(entry["plant_code"]),
            str(entry["parameter"]),
        )
    )
    counts = dict.fromkeys(permit_forecast.RISK_ORDER, 0)
    for entry in entries:
        counts[str(entry["risk_band"])] += 1
    return {
        "as_of": day.isoformat(),
        "lookback_days": lookback_days,
        "horizon_days": horizon_days,
        "entries": entries,
        "risk_counts": counts,
        "partial": not entries or any(entry["partial"] for entry in entries),
    }
