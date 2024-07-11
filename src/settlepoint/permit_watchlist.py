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
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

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


def add_snapshot(
    store: Store,
    actor: str | None,
    code: str,
    permit_code: str,
    parameter: str,
    averaging_period: str = "daily",
    lookback_days: int = 90,
    horizon_days: int = 90,
    as_of: str | None = None,
    load_reduction_pct: float = 0.0,
    note: str = "",
) -> Row:
    """Freeze today's forecast (or reduction scenario) for later review."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        if store.exists("permit_forecast_snapshots", code):
            raise duplicate("permit forecast snapshot", code)
        if load_reduction_pct:
            outcome = permit_forecast.forecast_scenario(
                store,
                permit_code,
                parameter,
                load_reduction_pct,
                averaging_period,
                lookback_days,
                horizon_days,
                as_of,
            )
            assessed = outcome["scenario"]
        else:
            outcome = permit_forecast.forecast_permit(
                store, permit_code, parameter, averaging_period, lookback_days, horizon_days, as_of
            )
            assessed = outcome
        store.execute(
            "INSERT INTO permit_forecast_snapshots (code, permit_code, parameter,"
            " averaging, as_of, lookback_days, horizon_days, load_reduction_pct,"
            " limit_value, projected_value, slope_per_day, headroom_pct, breach_date,"
            " risk_band, results_used, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                outcome["permit_code"],
                outcome["parameter"],
                outcome["averaging"],
                outcome["as_of"],
                lookback_days,
                horizon_days,
                load_reduction_pct,
                outcome["limit_value"],
                assessed.get("projected_value"),
                assessed.get("slope_per_day"),
                assessed.get("headroom_pct"),
                assessed.get("breach_date"),
                assessed["risk_band"],
                assessed["results_used"],
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "snapshot", "permit_forecast", code, str(outcome["permit_code"]))
    return store.fetch_code("permit_forecast_snapshots", "permit forecast snapshot", code)


def list_snapshots(
    store: Store, permit_code: str | None = None, parameter: str | None = None
) -> list[Row]:
    permit = specs.optional_code(permit_code, "permit")
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    return store.query_all(
        "SELECT * FROM permit_forecast_snapshots"
        " WHERE (? IS NULL OR permit_code = ?) AND (? IS NULL OR parameter = ?)"
        " ORDER BY as_of, code",
        (permit, permit, param, param),
    )
