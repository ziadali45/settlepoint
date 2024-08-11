"""CSO forecast verification, watchlist, scenarios and accuracy.

Verification ties a frozen forecast to the overflow event that
spilled (same catchment and window) or to explicit actuals;
accuracy scores probability (Brier) and volume bias.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import cso, ranking, specs
from settlepoint.errors import conflict, invalid
from settlepoint.network_overflows import get_overflow
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def list_forecasts(
    store: Store, profile_code: str | None = None, status: str | None = None
) -> list[Row]:
    rows = store.list_rows(
        "cso_forecasts",
        "starts_at DESC, code",
        {
            "profile_code": specs.optional_code(profile_code, "profile"),
            "status": specs.optional_choice(status, specs.CSO_FORECAST_STATUSES, "status"),
        },
    )
    return [cso.get_forecast(store, str(row["code"])) for row in rows]


def verify_forecast(
    store: Store,
    actor: str | None,
    code: str,
    verified_at: str,
    overflow_event_code: str | None = None,
    actual_spill_m3: float | None = None,
    actual_duration_hours: float | None = None,
) -> Row:
    """Verify an issued forecast against an event or measured actuals."""
    actor = require_actor(actor)
    verified = specs.parse_datetime(verified_at, "verified_at")
    manual_spill = (
        specs.require_non_negative(actual_spill_m3, "actual_spill_m3")
        if actual_spill_m3 is not None
        else None
    )
    manual_duration = (
        specs.require_non_negative(actual_duration_hours, "actual_duration_hours")
        if actual_duration_hours is not None
        else None
    )
    if overflow_event_code and (manual_spill is not None or manual_duration is not None):
        raise invalid(
            "overflow_event_code", "give either an overflow event or manual actuals, not both"
        )
    if not overflow_event_code and (manual_spill is None or manual_duration is None):
        raise invalid("actual_spill_m3", "manual verification needs spill volume and duration")
    with store.transaction():
        forecast = cso.get_forecast(store, code)
        if forecast["status"] != "issued":
            raise conflict(f"forecast is {forecast['status']}; only an issued one can verify")
        starts = specs.parse_datetime(str(forecast["starts_at"]), "starts_at")
        if verified < starts:
            raise invalid("verified_at", "must not precede the forecast start")
        event_code = None
        if overflow_event_code:
            event = get_overflow(store, overflow_event_code)
            if event["catchment_code"] != forecast["catchment_code"]:
                raise conflict("overflow event belongs to a different catchment")
            if event["status"] != "closed" or not event["ended_at"]:
                raise conflict("overflow event is not closed; duration is not final")
            event_start = specs.parse_datetime(str(event["started_at"]), "started_at")
            window_end = starts + timedelta(hours=float(forecast["duration_hours"]) + 12.0)
            if not starts <= event_start <= window_end:
                raise conflict("overflow event started outside the forecast window")
            already = store.query_one(
                "SELECT code FROM cso_forecasts WHERE overflow_event_code = ?", (event["code"],)
            )
            if already is not None:
                raise conflict(f"overflow event already verifies forecast {already['code']}")
            event_code = str(event["code"])
            spill = float(event["estimated_volume_m3"])
            duration = float(event["duration_hours"])
            spilled = 1
        else:
            spill = float(manual_spill or 0.0)
            duration = float(manual_duration or 0.0)
            if spill == 0 and duration > 0:
                raise invalid("actual_duration_hours", "a zero spill has zero duration")
            if spill > 0 and duration == 0:
                raise invalid("actual_duration_hours", "a spill needs its duration")
            spilled = 1 if spill > 0 else 0
        store.execute(
            "UPDATE cso_forecasts SET status = 'verified', overflow_event_code = ?,"
            " actual_spill_m3 = ?, actual_duration_hours = ?, spilled = ?,"
            " verified_at = ? WHERE code = ?",
            (
                event_code,
                spill,
                duration,
                spilled,
                specs.format_datetime(verified),
                forecast["code"],
            ),
        )
        store.audit(
            actor,
            "verify",
            "cso_forecast",
            str(forecast["code"]),
            f"spilled={spilled} volume={spill}",
        )
    payload = cso.get_forecast(store, str(forecast["code"]))
    probability = float(payload["spill_probability_pct"]) / 100.0
    payload["brier_score"] = round((probability - spilled) ** 2, 4)
    payload["outcome"] = outcome_label(probability, spilled)
    return payload


def outcome_label(probability: float, spilled: int) -> str:
    """Hit/miss/false-alarm label at the 50% probability threshold."""
    if spilled:
        return "hit" if probability >= 0.5 else "miss"
    return "false_alarm" if probability >= 0.5 else "correct_rejection"


def watchlist(
    store: Store,
    watchlist_rainfall_mm: float,
    watchlist_duration_hours: float,
    watchlist_wetness_index: float = 0.5,
    plant_code: str | None = None,
) -> Row:
    """Active CSO profiles ranked by spill risk for one storm."""
    plant = specs.optional_code(plant_code, "plant")
    assessed = [
        cso.assess_spill(
            store,
            str(p["code"]),
            watchlist_rainfall_mm,
            watchlist_duration_hours,
            watchlist_wetness_index,
        )
        for p in cso.list_profiles(store, status="active")
        if plant is None or p["plant_code"] == plant
    ]
    ranked = sorted(
        assessed,
        key=lambda a: (
            -float(a["spill_probability_pct"]),
            -float(a["predicted_spill_m3"]),
            str(a["profile_code"]),
        ),
    )
    band_counts = dict.fromkeys(specs.CSO_SEVERITY_BANDS, 0)
    for entry in ranked:
        band_counts[str(entry["severity_band"])] += 1
    return {
        "rainfall_mm": watchlist_rainfall_mm,
        "duration_hours": watchlist_duration_hours,
        "wetness_index": watchlist_wetness_index,
        "plant_code": plant,
        "profiles": ranked,
        "band_counts": band_counts,
        "highest_risk_profile": ranked[0]["profile_code"] if ranked else None,
        "total_predicted_spill_m3": ranking.total(ranked, "predicted_spill_m3", 1),
        "partial": not ranked,
    }


def scenario(
    store: Store,
    scenario_profile_code: str,
    scenario_rainfall_mm: float,
    scenario_duration_hours: float,
    scenario_wetness_index: float = 0.5,
    scenario_extra_storage_m3: float = 0.0,
    scenario_transfer_m3h: float = 0.0,
    scenario_rainfall_uplift_pct: float = 0.0,
) -> Row:
    """Base storm against extra storage, transfer or heavier rain."""
    if (
        scenario_extra_storage_m3 == 0
        and scenario_transfer_m3h == 0
        and scenario_rainfall_uplift_pct == 0
    ):
        raise invalid("extra_storage_m3", "a scenario needs storage, transfer or rainfall uplift")
    base = cso.assess_spill(
        store,
        scenario_profile_code,
        scenario_rainfall_mm,
        scenario_duration_hours,
        scenario_wetness_index,
    )
    changed = cso.assess_spill(
        store,
        scenario_profile_code,
        scenario_rainfall_mm,
        scenario_duration_hours,
        scenario_wetness_index,
        extra_storage_m3=scenario_extra_storage_m3,
        transfer_m3h=scenario_transfer_m3h,
        rainfall_uplift_pct=scenario_rainfall_uplift_pct,
    )
    return {
        "profile_code": base["profile_code"],
        "base": base,
        "scenario": changed,
        "spill_change_m3": round(
            float(changed["predicted_spill_m3"]) - float(base["predicted_spill_m3"]), 1
        ),
        "probability_change_pct_points": round(
            float(changed["spill_probability_pct"]) - float(base["spill_probability_pct"]), 1
        ),
        "avoids_spill": float(base["predicted_spill_m3"]) > 0
        and float(changed["predicted_spill_m3"]) == 0,
        "partial": bool(base["partial"]),
    }


def accuracy(store: Store, profile_code: str | None = None) -> Row:
    """Brier score, outcome counts and volume bias of verified forecasts."""
    verified = list_forecasts(store, profile_code, "verified")
    outcomes = {"hit": 0, "miss": 0, "false_alarm": 0, "correct_rejection": 0}
    brier: list[float] = []
    errors: list[float] = []
    for forecast in verified:
        probability = float(forecast["spill_probability_pct"]) / 100.0
        spilled = int(forecast["spilled"] or 0)
        brier.append((probability - spilled) ** 2)
        errors.append(
            float(forecast["actual_spill_m3"] or 0.0) - float(forecast["predicted_spill_m3"])
        )
        outcomes[outcome_label(probability, spilled)] += 1
    return {
        "profile_code": specs.optional_code(profile_code, "profile"),
        "verified_forecasts": len(verified),
        "outcomes": outcomes,
        "brier_score": ranking.mean(brier, 4),
        "volume_bias_m3": ranking.mean(errors, 1),
        "mean_absolute_volume_error_m3": ranking.mean([abs(error) for error in errors], 1),
        "spill_rate_pct": ranking.pct(sum(int(f["spilled"] or 0) for f in verified), len(verified)),
        "partial": len(verified) < 3,
    }


def profile_summary(store: Store, profile_code: str, year: int) -> Row:
    """Forecast counts and consent headroom for one calendar year."""
    checked_year = specs.require_int_between(year, "year", 2000, 2100)
    profile = cso.get_profile(store, profile_code)
    forecasts = store.query_one_required(
        "SELECT COUNT(*) AS total,"
        " SUM(CASE WHEN status = 'verified' THEN 1 ELSE 0 END) AS verified,"
        " SUM(CASE WHEN spilled = 1 THEN 1 ELSE 0 END) AS verified_spills,"
        " COALESCE(SUM(predicted_spill_m3), 0) AS predicted_spill_m3"
        " FROM cso_forecasts WHERE profile_code = ?"
        " AND substr(starts_at, 1, 4) = ?",
        (profile["code"], str(checked_year)),
    )
    events = store.query_one_required(
        "SELECT COUNT(*) AS spills,"
        " COALESCE(SUM(estimated_volume_m3), 0) AS spill_volume_m3"
        " FROM overflow_events WHERE catchment_code = ?"
        " AND substr(started_at, 1, 4) = ?",
        (profile["catchment_code"], str(checked_year)),
    )
    consent = int(profile["consent_spills_per_year"])
    spills = int(events["spills"])
    return {
        "profile_code": profile["code"],
        "catchment_code": profile["catchment_code"],
        "year": checked_year,
        "forecasts": int(forecasts["total"]),
        "verified_forecasts": int(forecasts["verified"] or 0),
        "verified_spills": int(forecasts["verified_spills"] or 0),
        "predicted_spill_m3": round(float(forecasts["predicted_spill_m3"]), 1),
        "overflow_events": spills,
        "overflow_volume_m3": round(float(events["spill_volume_m3"]), 1),
        "consent_spills_per_year": consent,
        "consent_headroom_spills": consent - spills,
        "over_consent": spills > consent,
        "partial": int(forecasts["total"]) == 0,
    }
