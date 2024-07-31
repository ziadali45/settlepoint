"""CSO forecast verification, watchlist, scenarios and accuracy.

Verification closes the loop the frozen forecast opened: either
the overflow event that actually spilled, checked to belong to
the same catchment and window, or explicit measured actuals for
a storm that did not spill. Accuracy then scores probability
with a Brier score and volume with signed bias, so a profile
that always cries wolf is visible as such.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import cso, specs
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
    payload["outcome"] = (
        "hit"
        if spilled and probability >= 0.5
        else "miss"
        if spilled
        else "false_alarm"
        if probability >= 0.5
        else "correct_rejection"
    )
    return payload
