"""Flow-meter calibration, verification and drift accounting.

Every load, consent and billing number downstream of a flow
meter inherits its error. Checks compare the meter against a
reference at a stated flow; the signed error, not just pass or
fail, is kept so drift between checks can be projected and
historical totals corrected with a stated factor instead of
quietly trusted.
"""

from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

CHECK_KINDS = ("calibration", "verification", "zero_check")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("suspect", "out_of_service", "retired"),
    "suspect": ("in_service", "out_of_service", "retired"),
    "out_of_service": ("in_service", "retired"),
    "retired": (),
}


def create_meter(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    range_max_m3h: float,
    *,
    location: str = "",
    accuracy_pct: float = 2.0,
    calibration_interval_days: int = 365,
    installed_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.FLOW_METER_KINDS, "kind")
    range_max = specs.require_positive(range_max_m3h, "range_max_m3h")
    accuracy = specs.require_positive(accuracy_pct, "accuracy_pct")
    if accuracy > 50.0:
        raise invalid("accuracy_pct", "must be at most 50")
    if (
        isinstance(calibration_interval_days, bool)
        or not isinstance(calibration_interval_days, int)
        or calibration_interval_days < 1
    ):
        raise invalid("calibration_interval_days", "must be a positive whole number")
    installed = specs.parse_date(installed_on, "installed_on").isoformat() if installed_on else None
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("flow_meters", code):
            raise duplicate("flow meter", code)
        store.execute(
            "INSERT INTO flow_meters (code, plant_code, name, kind, location,"
            " range_max_m3h, accuracy_pct, calibration_interval_days,"
            " installed_on, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                location.strip(),
                range_max,
                accuracy,
                calibration_interval_days,
                installed,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "flow_meter", code, str(plant["code"]))
    return get_meter(store, code)


def _error_pct(reference: float, meter: float) -> float:
    return round(100.0 * (meter - reference) / reference, 3)


def latest_check(store: Store, meter_code: str) -> dict[str, Any] | None:
    return store.query_one(
        "SELECT * FROM flow_meter_checks WHERE meter_code = ?"
        " ORDER BY checked_on DESC, code DESC LIMIT 1",
        (meter_code,),
    )


def get_meter(store: Store, code: str) -> dict[str, Any]:
    meter = store.fetch_code("flow_meters", "flow meter", code)
    check = latest_check(store, str(meter["code"]))
    return {
        **meter,
        "latest_check_on": check["checked_on"] if check else None,
        "latest_error_pct": _error_pct(float(check["reference_m3h"]), float(check["meter_m3h"]))
        if check
        else None,
        "next_due_on": check["next_due_on"] if check else None,
    }


def list_meters(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "flow_meters", "plant_code, code", plant_code, status, specs.FLOW_METER_STATUSES
    )
    return [get_meter(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.FLOW_METER_STATUSES, "status")
    with store.transaction():
        meter = store.fetch_code("flow_meters", "flow meter", code)
        specs.require_transition("flow meter", TRANSITIONS, str(meter["status"]), target)
        if target == "in_service" and meter["status"] == "suspect":
            check = latest_check(store, str(meter["code"]))
            if check is None or check["result"] == "fail":
                raise conflict("a suspect meter needs a passing check before returning")
        store.execute("UPDATE flow_meters SET status = ? WHERE code = ?", (target, meter["code"]))
        store.audit(actor, "status", "flow_meter", str(meter["code"]), target)
    return get_meter(store, str(meter["code"]))


def record_check(
    store: Store,
    actor: str | None,
    code: str,
    meter_code: str,
    checked_on: str,
    reference_m3h: float,
    meter_m3h: float,
    *,
    check_kind: str = "verification",
    technician: str = "",
    note: str = "",
) -> dict[str, Any]:
    """Record a reference comparison; result derives from accuracy.

    The result is computed, not asserted: within the meter's
    stated accuracy is a pass, within twice it an adjustment is
    recorded, beyond that a fail that marks the meter suspect.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(checked_on, "checked_on")
    kind = specs.require_choice(check_kind, CHECK_KINDS, "check_kind")
    reference = specs.require_positive(reference_m3h, "reference_m3h")
    reading = specs.require_non_negative(meter_m3h, "meter_m3h")
    with store.transaction():
        meter = store.fetch_code("flow_meters", "flow meter", meter_code)
        if meter["status"] == "retired":
            raise conflict("a retired meter cannot be checked back into service")
        if reference > float(meter["range_max_m3h"]):
            raise invalid("reference_m3h", "reference flow exceeds the meter range")
        if store.exists("flow_meter_checks", code):
            raise duplicate("flow meter check", code)
        error = _error_pct(reference, reading)
        accuracy = float(meter["accuracy_pct"])
        result = (
            "pass"
            if abs(error) <= accuracy
            else "adjusted"
            if abs(error) <= 2 * accuracy
            else "fail"
        )
        next_due = day + timedelta(days=int(meter["calibration_interval_days"]))
        store.execute(
            "INSERT INTO flow_meter_checks (code, meter_code, checked_on,"
            " check_kind, reference_m3h, meter_m3h, result, technician,"
            " next_due_on, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                meter["code"],
                day.isoformat(),
                kind,
                reference,
                reading,
                result,
                technician.strip(),
                next_due.isoformat() if kind == "calibration" else None,
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        if result == "fail" and meter["status"] == "in_service":
            store.execute(
                "UPDATE flow_meters SET status = 'suspect' WHERE code = ?", (meter["code"],)
            )
        store.audit(actor, "check", "flow_meter", str(meter["code"]), f"{result} {error}%")
    row = store.fetch_code("flow_meter_checks", "flow meter check", code)
    return {**row, "error_pct": _error_pct(reference, reading)}


def list_checks(
    store: Store, meter_code: str | None = None, result: str | None = None
) -> list[dict[str, Any]]:
    meter = specs.optional_code(meter_code, "meter")
    outcome = specs.optional_choice(result, specs.CALIBRATION_RESULTS, "result")
    rows = store.query_all(
        "SELECT * FROM flow_meter_checks"
        " WHERE (? IS NULL OR meter_code = ?) AND (? IS NULL OR result = ?)"
        " ORDER BY checked_on DESC, code",
        (meter, meter, outcome, outcome),
    )
    return [
        {**row, "error_pct": _error_pct(float(row["reference_m3h"]), float(row["meter_m3h"]))}
        for row in rows
    ]


def due_meters(
    store: Store, plant_code: str | None = None, as_of: str | None = None, within_days: int = 30
) -> dict[str, Any]:
    """Meters overdue or due soon, including never-calibrated ones."""
    day = specs.as_of_day(as_of)
    horizon = specs.require_within_days(within_days)
    due: list[dict[str, Any]] = []
    for meter in list_meters(store, plant_code):
        if meter["status"] == "retired":
            continue
        next_due = meter["next_due_on"]
        if next_due is None:
            due.append({**meter, "due_state": "never_calibrated", "days_left": None})
            continue
        days_left = (specs.parse_date(str(next_due), "next_due_on") - day).days
        if days_left <= horizon:
            due.append(
                {
                    **meter,
                    "due_state": "overdue" if days_left < 0 else "due_soon",
                    "days_left": days_left,
                }
            )
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "due": due,
        "overdue": sum(1 for item in due if item["due_state"] != "due_soon"),
        "partial": False,
    }


def correction_factor(store: Store, meter_code: str) -> dict[str, Any]:
    """Factor to correct recorded totals, from the latest checks.

    Uses the median signed error of the last three checks so one
    bad comparison does not rewrite history on its own.
    """
    meter = get_meter(store, meter_code)
    checks = list_checks(store, str(meter["code"]))[:3]
    errors = [float(check["error_pct"]) for check in checks]
    median_error = statistics.median(errors) if errors else None
    return {
        "meter_code": meter["code"],
        "checks_used": len(errors),
        "median_error_pct": round(median_error, 3) if median_error is not None else None,
        "correction_factor": round(100.0 / (100.0 + median_error), 6)
        if median_error is not None
        else None,
        "partial": not errors,
    }


def drift_report(store: Store, meter_code: str) -> dict[str, Any]:
    """Signed-error drift between first and latest checks.

    A straight-line projection to the accuracy limit is stated
    as such; with fewer than two checks there is no drift to
    project and the answer is partial.
    """
    meter = get_meter(store, meter_code)
    checks = list(reversed(list_checks(store, str(meter["code"]))))
    if len(checks) < 2:
        return {
            "meter_code": meter["code"],
            "checks": len(checks),
            "drift_pct_per_year": None,
            "projected_limit_on": None,
            "partial": True,
        }
    first, last = checks[0], checks[-1]
    first_day = specs.parse_date(str(first["checked_on"]), "checked_on")
    last_day = specs.parse_date(str(last["checked_on"]), "checked_on")
    span_days = max((last_day - first_day).days, 1)
    drift_per_year = (float(last["error_pct"]) - float(first["error_pct"])) * 365.0 / span_days
    accuracy = float(meter["accuracy_pct"])
    current = abs(float(last["error_pct"]))
    projected = None
    if abs(drift_per_year) > 0 and current < accuracy:
        years = (accuracy - current) / abs(drift_per_year)
        projected = (last_day + timedelta(days=int(years * 365))).isoformat()
    return {
        "meter_code": meter["code"],
        "checks": len(checks),
        "first_error_pct": first["error_pct"],
        "latest_error_pct": last["error_pct"],
        "drift_pct_per_year": round(drift_per_year, 3),
        "accuracy_pct": accuracy,
        "projected_limit_on": projected,
        "already_beyond_accuracy": current > accuracy,
        "partial": False,
    }


def meter_summary(store: Store, plant_code: str) -> dict[str, Any]:
    """Fleet state: suspect meters, overdue calibrations, worst error."""
    plant = plants.get_plant(store, plant_code)
    meters = list_meters(store, str(plant["code"]))
    due = due_meters(store, str(plant["code"]))
    errors = [
        abs(float(meter["latest_error_pct"]))
        for meter in meters
        if meter["latest_error_pct"] is not None
    ]
    return {
        "plant_code": plant["code"],
        "meters": len(meters),
        "in_service": sum(1 for meter in meters if meter["status"] == "in_service"),
        "suspect": [meter["code"] for meter in meters if meter["status"] == "suspect"],
        "never_calibrated": [
            item["code"] for item in due["due"] if item["due_state"] == "never_calibrated"
        ],
        "overdue_or_due_soon": len(due["due"]),
        "worst_latest_error_pct": round(max(errors), 3) if errors else None,
        "mean_latest_error_pct": ranking.mean(errors, 3),
        "partial": not meters,
    }


def corrected_total(
    store: Store, meter_code: str, recorded_m3: float, days: float
) -> dict[str, Any]:
    """Correct a recorded total and state its uncertainty band.

    The band uses the meter's stated accuracy, so a corrected
    consent total never pretends to be exact.
    """
    recorded = specs.require_non_negative(recorded_m3, "recorded_m3")
    span = specs.require_positive(days, "days")
    factor = correction_factor(store, meter_code)
    meter = get_meter(store, meter_code)
    if factor["correction_factor"] is None:
        return {
            "meter_code": meter["code"],
            "recorded_m3": recorded,
            "corrected_m3": None,
            "partial": True,
        }
    corrected = recorded * float(factor["correction_factor"])
    band = corrected * float(meter["accuracy_pct"]) / 100.0
    return {
        "meter_code": meter["code"],
        "recorded_m3": recorded,
        "days": span,
        "correction_factor": factor["correction_factor"],
        "corrected_m3": round(corrected, 1),
        "uncertainty_m3": round(band, 1),
        "corrected_low_m3": round(corrected - band, 1),
        "corrected_high_m3": round(corrected + band, 1),
        "mean_daily_m3": round(corrected / span, 1),
        "partial": False,
    }
