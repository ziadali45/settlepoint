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


