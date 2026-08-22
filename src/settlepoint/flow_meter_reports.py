"""Flow-meter reporting: due lists, drift and corrected totals.

Recording meters and checks lives in ``flow_meters``; this
module reads that record back as the answers operators act on:
which meters are due, how far the signed error has drifted, the
factor that corrects historical totals, and the fleet summary.
"""

from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Any

from settlepoint import entity_shapes, specs
from settlepoint.flow_meters import get_meter, list_checks, list_meters
from settlepoint.store import Store

_DUE = entity_shapes.DueShape("retired", "next_due_on", "never_calibrated")


def due_meters(
    store: Store, plant_code: str | None = None, as_of: str | None = None, within_days: int = 30
) -> dict[str, Any]:
    """Meters overdue or due soon, including never-calibrated ones."""
    return entity_shapes.plant_due_list(store, list_meters, _DUE, plant_code, as_of, within_days)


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
