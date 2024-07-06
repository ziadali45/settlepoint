"""Wet-weather flow management.

Each plant carries a profile: pass-forward capacity, dry-weather
flow and a runoff coefficient. A forecast turns rainfall over the
catchment into runoff volume and a triangular-hydrograph peak
(peak excess rate is twice the mean excess rate), scaled by
antecedent wetness, then compares the volume that cannot pass
forward against storm-tank storage actually available. Every
constant is stated in the payload so the arithmetic reproduces.
Verified forecasts feed bias and error statistics, so a plant can
see whether its forecasts run hot or cold.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs, storm_tanks
from settlepoint.errors import conflict, duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

MAX_EFFECTIVE_RUNOFF_COEFFICIENT = 0.95


def set_profile(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    pass_forward_m3h: float,
    dry_weather_flow_m3h: float,
    runoff_coefficient: float,
    catchment_area_ha: float | None = None,
) -> dict[str, Any]:
    """Create or update the one wet-weather profile a plant carries."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    pass_forward = specs.require_positive(pass_forward_m3h, "pass_forward_m3h")
    dwf = specs.require_non_negative(dry_weather_flow_m3h, "dry_weather_flow_m3h")
    if dwf >= pass_forward:
        raise invalid("dry_weather_flow_m3h", "must be below pass-forward capacity")
    coefficient = specs.require_positive(runoff_coefficient, "runoff_coefficient")
    if coefficient > 1:
        raise invalid("runoff_coefficient", "must not exceed 1")
    area = (
        None
        if catchment_area_ha is None
        else specs.require_positive(catchment_area_ha, "catchment_area_ha")
    )
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        existing = store.query_one(
            "SELECT * FROM wet_weather_profiles WHERE plant_code = ?", (plant["code"],)
        )
        if existing is not None and existing["code"] != code:
            raise conflict(f"plant already has profile {existing['code']}")
        by_code = store.query_one("SELECT * FROM wet_weather_profiles WHERE code = ?", (code,))
        if by_code is not None and by_code["plant_code"] != plant["code"]:
            raise conflict(f"profile {code} belongs to plant {by_code['plant_code']}")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO wet_weather_profiles (code, plant_code, pass_forward_m3h,"
            " dry_weather_flow_m3h, runoff_coefficient, catchment_area_ha,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (code) DO UPDATE SET pass_forward_m3h = excluded.pass_forward_m3h,"
            " dry_weather_flow_m3h = excluded.dry_weather_flow_m3h,"
            " runoff_coefficient = excluded.runoff_coefficient,"
            " catchment_area_ha = excluded.catchment_area_ha,"
            " updated_at = excluded.updated_at",
            (code, plant["code"], pass_forward, dwf, coefficient, area, now, now),
        )
        store.audit(actor, "set", "wet_weather_profile", code, str(plant["code"]))
    return get_profile(store, code)


def get_profile(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("wet_weather_profiles", "wet-weather profile", code)


def profile_for_plant(store: Store, plant_code: str) -> dict[str, Any]:
    plant = plants.get_plant(store, plant_code)
    row = store.query_one(
        "SELECT * FROM wet_weather_profiles WHERE plant_code = ?", (plant["code"],)
    )
    if row is None:
        raise not_found("wet-weather profile for plant", str(plant["code"]))
    return row


def list_profiles(store: Store) -> list[dict[str, Any]]:
    return store.query_all("SELECT * FROM wet_weather_profiles ORDER BY plant_code, code")


def catchment_area(store: Store, profile: dict[str, Any]) -> tuple[float, str]:
    """Profile override, else the plant's active catchment area."""
    if profile["catchment_area_ha"] is not None:
        return float(profile["catchment_area_ha"]), "profile"
    row = store.query_one_required(
        "SELECT COALESCE(SUM(area_ha), 0) AS area, COUNT(*) AS n FROM catchments"
        " WHERE plant_code = ? AND status = 'active'",
        (profile["plant_code"],),
    )
    if not int(row["n"]) or float(row["area"]) <= 0:
        raise invalid(
            "catchment_area_ha", "no active catchments for the plant and no profile area override"
        )
    return float(row["area"]), "catchments"


def assess(
    store: Store,
    plant_code: str,
    rainfall_mm: float,
    duration_hours: float,
    wetness_index: float = 0.5,
) -> dict[str, Any]:
    """Forecast arithmetic for one storm, without recording it."""
    rain = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    duration = specs.require_positive(duration_hours, "duration_hours")
    wetness = specs.require_non_negative(wetness_index, "wetness_index")
    if wetness > 1:
        raise invalid("wetness_index", "must not exceed 1")
    profile = profile_for_plant(store, plant_code)
    area, area_source = catchment_area(store, profile)
    effective = min(
        MAX_EFFECTIVE_RUNOFF_COEFFICIENT,
        float(profile["runoff_coefficient"]) * (0.7 + 0.6 * wetness),
    )
    runoff = rain * area * 10.0 * effective
    dwf = float(profile["dry_weather_flow_m3h"])
    pass_forward = float(profile["pass_forward_m3h"])
    peak = dwf + 2.0 * runoff / duration
    excess = 0.0 if peak <= pass_forward else runoff * ((peak - pass_forward) / (peak - dwf)) ** 2
    storage = storm_tanks.readiness(store, str(profile["plant_code"]))
    available = float(storage["available_m3"])
    drawdown = max(0.0, excess - available)
    if peak <= pass_forward:
        recommendation = "none"
    elif drawdown <= 0:
        recommendation = "monitor"
    elif peak > 1.5 * pass_forward:
        recommendation = "urgent_drawdown"
    else:
        recommendation = "drawdown"
    return {
        "plant_code": profile["plant_code"],
        "rainfall_mm": rain,
        "duration_hours": duration,
        "wetness_index": wetness,
        "catchment_area_ha": area,
        "catchment_area_source": area_source,
        "runoff_coefficient": profile["runoff_coefficient"],
        "effective_runoff_coefficient": round(effective, 4),
        "predicted_runoff_m3": round(runoff, 1),
        "dry_weather_flow_m3h": dwf,
        "pass_forward_m3h": pass_forward,
        "predicted_peak_m3h": round(peak, 1),
        "peak_over_pass_forward_pct": ranking.pct(peak - pass_forward, pass_forward),
        "excess_m3": round(excess, 1),
        "storage_available_m3": available,
        "storage_headroom_m3": round(available - excess, 1),
        "headroom_hours_at_peak_excess": (
            round(available / (peak - pass_forward), 2) if peak > pass_forward else None
        ),
        "drawdown_needed_m3": round(drawdown, 1),
        "recommendation": recommendation,
        "partial": bool(storage["partial"]),
    }


def issue_forecast(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    issued_at: str,
    starts_at: str,
    duration_hours: float,
    rainfall_mm: float,
    wetness_index: float = 0.5,
) -> dict[str, Any]:
    """Record a forecast, superseding the plant's live one."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    issued = specs.parse_datetime(issued_at, "issued_at")
    starts = specs.parse_datetime(starts_at, "starts_at")
    if starts < issued:
        raise invalid("starts_at", "must not precede issued_at")
    with store.transaction():
        result = assess(store, plant_code, rainfall_mm, duration_hours, wetness_index)
        if store.exists("wet_weather_forecasts", code):
            raise duplicate("wet-weather forecast", code)
        store.execute(
            "UPDATE wet_weather_forecasts SET status = 'superseded'"
            " WHERE plant_code = ? AND status = 'issued'",
            (result["plant_code"],),
        )
        store.execute(
            "INSERT INTO wet_weather_forecasts (code, plant_code, issued_at, starts_at,"
            " duration_hours, rainfall_mm, wetness_index, catchment_area_ha,"
            " predicted_runoff_m3, predicted_peak_m3h, excess_m3, storage_available_m3,"
            " recommendation, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?)",
            (
                code,
                result["plant_code"],
                specs.format_datetime(issued),
                specs.format_datetime(starts),
                result["duration_hours"],
                result["rainfall_mm"],
                result["wetness_index"],
                result["catchment_area_ha"],
                result["predicted_runoff_m3"],
                result["predicted_peak_m3h"],
                result["excess_m3"],
                result["storage_available_m3"],
                result["recommendation"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "issue", "wet_weather_forecast", code, str(result["recommendation"]))
    return get_forecast(store, code)


def get_forecast(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("wet_weather_forecasts", "wet-weather forecast", code)
    lead = (
        specs.parse_datetime(str(row["starts_at"]), "starts_at")
        - specs.parse_datetime(str(row["issued_at"]), "issued_at")
    ).total_seconds() / 3600.0
    payload = {**row, "lead_hours": round(lead, 2)}
    if row["actual_peak_m3h"] is not None:
        error = float(row["actual_peak_m3h"]) - float(row["predicted_peak_m3h"])
        payload["peak_error_m3h"] = round(error, 1)
        payload["peak_error_pct"] = ranking.pct(error, float(row["predicted_peak_m3h"]))
    return payload


def list_forecasts(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_rows(
        "wet_weather_forecasts",
        "starts_at DESC, code",
        specs.code_status_filters(
            "plant_code", plant_code, "plant", status, specs.WET_WEATHER_FORECAST_STATUSES
        ),
    )
    return [get_forecast(store, str(row["code"])) for row in rows]


def record_actual(
    store: Store,
    actor: str | None,
    code: str,
    actual_peak_m3h: float,
    actual_rainfall_mm: float,
    observed_at: str,
) -> dict[str, Any]:
    """Verify an issued forecast against what the storm did."""
    actor = require_actor(actor)
    peak = specs.require_non_negative(actual_peak_m3h, "actual_peak_m3h")
    rain = specs.require_non_negative(actual_rainfall_mm, "actual_rainfall_mm")
    observed = specs.parse_datetime(observed_at, "observed_at")
    with store.transaction():
        row = store.fetch_code("wet_weather_forecasts", "wet-weather forecast", code)
        if row["status"] != "issued":
            raise conflict(f"forecast is {row['status']}; only an issued one can verify")
        if observed < specs.parse_datetime(str(row["starts_at"]), "starts_at"):
            raise invalid("observed_at", "must not precede the forecast start")
        store.execute(
            "UPDATE wet_weather_forecasts SET actual_peak_m3h = ?, actual_rainfall_mm = ?,"
            " observed_at = ?, status = 'verified' WHERE code = ?",
            (peak, rain, specs.format_datetime(observed), row["code"]),
        )
        store.audit(actor, "verify", "wet_weather_forecast", str(row["code"]), str(peak))
    return get_forecast(store, str(row["code"]))
