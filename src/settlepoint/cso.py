"""Combined sewer overflow (CSO) spill-risk forecasting.

A profile pins one catchment overflow: pass-forward rate, local
storage and runoff behaviour. A forecast turns rainfall over the
catchment, scaled by antecedent wetness, into inflow volume and
compares it with what pass-forward plus storage can hold during
the event; the excess is the expected spill. Probability is a
stated logistic in the inflow/capacity ratio, so a forecast at
exactly capacity is a coin flip, not a certainty either way.
Issued forecasts freeze their inputs and arithmetic; verification
later ties them to the overflow event that actually happened.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MAX_EFFECTIVE_RUNOFF = 0.95


def severity_band(probability_pct: float) -> str:
    if probability_pct < 10.0:
        return "low"
    if probability_pct < 35.0:
        return "moderate"
    if probability_pct < 65.0:
        return "high"
    return "severe"


def create_profile(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    pass_forward_m3h: float,
    dry_weather_flow_m3h: float,
    storage_m3: float,
    runoff_coefficient: float,
    consent_spills_per_year: int,
    receiving_water: str = "",
) -> Row:
    """Create the one CSO profile a catchment overflow carries."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    pass_forward = specs.require_positive(pass_forward_m3h, "pass_forward_m3h")
    dwf = specs.require_non_negative(dry_weather_flow_m3h, "dry_weather_flow_m3h")
    if dwf >= pass_forward:
        raise invalid("dry_weather_flow_m3h", "must be below pass-forward capacity")
    storage = specs.require_non_negative(storage_m3, "storage_m3")
    coefficient = specs.require_positive_at_most(runoff_coefficient, "runoff_coefficient", 1.0)
    consent = specs.require_non_negative_int(consent_spills_per_year, "consent_spills_per_year")
    water = specs.optional_text(receiving_water, "receiving_water")
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        if store.exists("cso_profiles", code):
            raise duplicate("CSO profile", code)
        existing = store.query_one(
            "SELECT code FROM cso_profiles WHERE catchment_code = ?", (catchment["code"],)
        )
        if existing is not None:
            raise conflict(f"catchment already has CSO profile {existing['code']}")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO cso_profiles (code, catchment_code, receiving_water,"
            " pass_forward_m3h, dry_weather_flow_m3h, storage_m3,"
            " runoff_coefficient, consent_spills_per_year, status,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)",
            (
                code,
                catchment["code"],
                water,
                pass_forward,
                dwf,
                storage,
                coefficient,
                consent,
                now,
                now,
            ),
        )
        store.audit(actor, "create", "cso_profile", code, f"catchment={catchment['code']}")
    return get_profile(store, code)


def get_profile(store: Store, code: str) -> Row:
    row = store.fetch_code("cso_profiles", "CSO profile", code)
    catchment = get_catchment(store, str(row["catchment_code"]))
    live = store.query_one(
        "SELECT code FROM cso_forecasts WHERE profile_code = ? AND status = 'issued'"
        " ORDER BY starts_at DESC, code DESC LIMIT 1",
        (row["code"],),
    )
    return {
        **row,
        "plant_code": catchment["plant_code"],
        "catchment_area_ha": catchment["area_ha"],
        "live_forecast_code": live["code"] if live else None,
        "partial": live is None,
    }


def list_profiles(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    profile_status = specs.optional_choice(status, specs.CSO_PROFILE_STATUSES, "status")
    rows = store.query_all(
        "SELECT code FROM cso_profiles WHERE (? IS NULL OR catchment_code = ?)"
        " AND (? IS NULL OR status = ?) ORDER BY catchment_code, code",
        (catchment, catchment, profile_status, profile_status),
    )
    return [get_profile(store, str(row["code"])) for row in rows]


def set_profile_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.CSO_PROFILE_STATUSES, "status")
    with store.transaction():
        profile = get_profile(store, code)
        if profile["status"] == target:
            raise conflict(f"CSO profile is already {target}")
        store.execute(
            "UPDATE cso_profiles SET status = ?, updated_at = ? WHERE code = ?",
            (target, specs.format_datetime(specs.now_utc()), profile["code"]),
        )
        store.audit(
            actor, "status", "cso_profile", str(profile["code"]), f"{profile['status']}->{target}"
        )
    return get_profile(store, str(profile["code"]))


def assess_spill(
    store: Store,
    profile_code: str,
    rainfall_mm: float,
    duration_hours: float,
    wetness_index: float = 0.5,
    extra_storage_m3: float = 0.0,
    transfer_m3h: float = 0.0,
    rainfall_uplift_pct: float = 0.0,
) -> Row:
    """Spill arithmetic for one storm, without recording a forecast."""
    rain = specs.require_non_negative(rainfall_mm, "rainfall_mm")
    duration = specs.require_positive(duration_hours, "duration_hours")
    wetness = specs.require_non_negative(wetness_index, "wetness_index")
    if wetness > 1:
        raise invalid("wetness_index", "must not exceed 1")
    extra = specs.require_non_negative(extra_storage_m3, "extra_storage_m3")
    transfer = specs.require_non_negative(transfer_m3h, "transfer_m3h")
    uplift = specs.require_non_negative(rainfall_uplift_pct, "rainfall_uplift_pct")
    if uplift > 200.0:
        raise invalid("rainfall_uplift_pct", "must not exceed 200")
    profile = get_profile(store, profile_code)
    area = float(profile["catchment_area_ha"])
    effective = min(
        MAX_EFFECTIVE_RUNOFF, float(profile["runoff_coefficient"]) * (0.7 + 0.6 * wetness)
    )
    effective_rain = rain * (1.0 + uplift / 100.0)
    runoff = effective_rain * area * 10.0 * effective
    dwf = float(profile["dry_weather_flow_m3h"])
    pass_forward = float(profile["pass_forward_m3h"]) + transfer
    storage = float(profile["storage_m3"]) + extra
    inflow = runoff + dwf * duration
    capacity = pass_forward * duration + storage
    spill = max(0.0, inflow - capacity)
    peak = dwf + 2.0 * runoff / duration
    probability = 100.0 / (1.0 + math.exp(-8.0 * (inflow / capacity - 1.0)))
    expected_duration = min(duration, spill / (peak - pass_forward)) if spill > 0 else 0.0
    return {
        "profile_code": profile["code"],
        "catchment_code": profile["catchment_code"],
        "plant_code": profile["plant_code"],
        "rainfall_mm": rain,
        "effective_rainfall_mm": round(effective_rain, 2),
        "duration_hours": duration,
        "wetness_index": wetness,
        "catchment_area_ha": area,
        "effective_runoff_coefficient": round(effective, 4),
        "predicted_runoff_m3": round(runoff, 1),
        "inflow_m3": round(inflow, 1),
        "capacity_m3": round(capacity, 1),
        "predicted_spill_m3": round(spill, 1),
        "headroom_m3": round(capacity - inflow, 1),
        "storage_available_m3": storage,
        "pass_forward_m3h": pass_forward,
        "predicted_peak_m3h": round(peak, 1),
        "spill_probability_pct": round(probability, 1),
        "severity_band": severity_band(probability),
        "expected_duration_hours": round(expected_duration, 2),
        "storage_needed_to_avoid_spill_m3": round(spill, 1),
        "partial": profile["status"] != "active",
    }


def issue_forecast(
    store: Store,
    actor: str | None,
    code: str,
    profile_code: str,
    issued_at: str,
    starts_at: str,
    rainfall_mm: float,
    duration_hours: float,
    wetness_index: float = 0.5,
    note: str = "",
) -> Row:
    """Freeze a spill forecast, superseding the profile's live one."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    issued = specs.parse_datetime(issued_at, "issued_at")
    starts = specs.parse_datetime(starts_at, "starts_at")
    if starts < issued:
        raise invalid("starts_at", "must not precede issued_at")
    note_text = specs.optional_text(note, "note")
    with store.transaction():
        result = assess_spill(store, profile_code, rainfall_mm, duration_hours, wetness_index)
        if result["partial"]:
            raise conflict("CSO profile is suspended; forecasts are refused")
        if store.exists("cso_forecasts", code):
            raise duplicate("CSO forecast", code)
        store.execute(
            "UPDATE cso_forecasts SET status = 'superseded'"
            " WHERE profile_code = ? AND status = 'issued'",
            (result["profile_code"],),
        )
        store.execute(
            "INSERT INTO cso_forecasts (code, profile_code, issued_at, starts_at,"
            " duration_hours, rainfall_mm, wetness_index, predicted_runoff_m3,"
            " predicted_spill_m3, spill_probability_pct, severity_band,"
            " expected_duration_hours, headroom_m3, status, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?)",
            (
                code,
                result["profile_code"],
                specs.format_datetime(issued),
                specs.format_datetime(starts),
                result["duration_hours"],
                result["rainfall_mm"],
                result["wetness_index"],
                result["predicted_runoff_m3"],
                result["predicted_spill_m3"],
                result["spill_probability_pct"],
                result["severity_band"],
                result["expected_duration_hours"],
                result["headroom_m3"],
                note_text,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "issue", "cso_forecast", code, str(result["severity_band"]))
    return get_forecast(store, code)


def get_forecast(store: Store, code: str) -> Row:
    row = store.fetch_code("cso_forecasts", "CSO forecast", code)
    profile = get_profile(store, str(row["profile_code"]))
    lead = specs.parse_datetime(str(row["starts_at"]), "starts_at") - specs.parse_datetime(
        str(row["issued_at"]), "issued_at"
    )
    payload = {
        **row,
        "catchment_code": profile["catchment_code"],
        "plant_code": profile["plant_code"],
        "lead_hours": round(lead.total_seconds() / 3600.0, 2),
    }
    if row["actual_spill_m3"] is not None:
        payload["spill_error_m3"] = round(
            float(row["actual_spill_m3"]) - float(row["predicted_spill_m3"]), 1
        )
    return payload

