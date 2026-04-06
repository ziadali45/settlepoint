"""Confidence, recalibration-due and watchlist reporting.

The headline grade for a model comes from its pooled accepted
verification events when any exist, because those were held back
from tuning; without verification the calibration grade is
reported as provisional, never as settled confidence. The
recalibration clock runs from the end of the latest accepted
calibration event (or the build date when there is none) plus
the model's stated interval. A model is due when that date has
passed, when an open recalibration task is overdue, or when its
verification grade is D/E or materially worse than calibration.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import hydro_cal, hydro_cal_metrics, specs
from settlepoint.network import get_catchment
from settlepoint.store import Store

Row = dict[str, Any]
_GRADE_RANK = {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "ungraded": 0}
DUE_SOON_DAYS = 90


def _accepted_events(store: Store, model_code: str, kind: str) -> list[Row]:
    return [
        event
        for event in hydro_cal.list_events(store, model_code=model_code, kind=kind)
        if event["status"] == "accepted"
    ]


def _open_tasks(store: Store, model_code: str) -> list[Row]:
    return store.query_all(
        "SELECT * FROM hydro_cal_recalibrations WHERE model_code = ?"
        " AND status IN ('open', 'scheduled') ORDER BY due_on, code",
        (model_code,),
    )


def _pooled(store: Store, events: list[Row]) -> Row:
    if not events:
        return {"events": 0, **hydro_cal_metrics.evaluate_points([])}
    return hydro_cal_metrics.pooled_metrics(store, [str(event["code"]) for event in events])


def model_confidence(store: Store, code: str, as_of: str | None = None) -> Row:
    """Calibration vs verification fit and recalibration state."""
    model = hydro_cal.get_model(store, code)
    day = specs.as_of_day(as_of)
    calibration_events = _accepted_events(store, str(model["code"]), "calibration")
    verification_events = _accepted_events(store, str(model["code"]), "verification")
    calibration = _pooled(store, calibration_events)
    verification = _pooled(store, verification_events)
    last_calibration = (
        max(str(event["ended_on"]) for event in calibration_events) if calibration_events else None
    )
    clock_start = last_calibration or str(model["built_on"])
    due_on = specs.parse_date(clock_start, "clock_start") + timedelta(
        days=int(model["recal_interval_days"])
    )
    tasks = _open_tasks(store, str(model["code"]))
    overdue_tasks = [task for task in tasks if str(task["due_on"]) < day.isoformat()]
    problems = _problems(calibration, verification, due_on.isoformat(), day.isoformat(), tasks)
    headline = verification if verification_events else calibration
    return {
        "model_code": model["code"],
        "catchment_code": model["catchment_code"],
        "plant_code": model["plant_code"],
        "version_label": model["version_label"],
        "status": model["status"],
        "roughness_basis": model["roughness_basis"],
        "as_of": day.isoformat(),
        "calibration": calibration,
        "verification": verification,
        "grade": headline["grade"],
        "confidence": headline["confidence"],
        "grade_basis": "verification" if verification_events else "calibration_provisional",
        "provisional": not verification_events,
        "last_calibration_on": last_calibration,
        "recalibration_due_on": due_on.isoformat(),
        "days_to_recalibration": (due_on - day).days,
        "recalibration_overdue": due_on < day,
        "open_recalibrations": len(tasks),
        "overdue_recalibrations": len(overdue_tasks),
        "problems": problems,
        "partial": not calibration_events,
        "model": hydro_cal_metrics.MODEL,
    }


def _problems(
    calibration: Row, verification: Row, due_on: str, as_of: str, tasks: list[Row]
) -> list[str]:
    problems: list[str] = []
    if not calibration["events"]:
        problems.append("no_accepted_calibration")
    if calibration["events"] and not verification["events"]:
        problems.append("no_verification")
    if verification["grade"] in ("D", "E"):
        problems.append("verification_grade_low")
    gap = _GRADE_RANK[str(calibration["grade"])] - _GRADE_RANK[str(verification["grade"])]
    if verification["events"] and gap >= 2:
        problems.append("verification_worse_than_calibration")
    if due_on < as_of:
        problems.append("recalibration_overdue")
    if any(str(task["due_on"]) < as_of for task in tasks):
        problems.append("recalibration_task_overdue")
    return problems


def catchment_confidence(store: Store, catchment_code: str, as_of: str | None = None) -> Row:
    """Confidence of the catchment's active model, if it has one."""
    catchment = get_catchment(store, catchment_code)
    model = hydro_cal.active_model(store, str(catchment["code"]))
    if model is None:
        return {
            "catchment_code": catchment["code"],
            "plant_code": catchment["plant_code"],
            "model_code": None,
            "grade": "ungraded",
            "confidence": "no_active_model",
            "problems": ["no_active_model"],
            "partial": True,
        }
    return model_confidence(store, str(model["code"]), as_of)


def _active_confidences(store: Store, plant_code: str | None, as_of: str | None) -> list[Row]:
    models = hydro_cal.list_models(store, plant_code=plant_code, status="active")
    return [model_confidence(store, str(model["code"]), as_of) for model in models]


def due_models(
    store: Store,
    plant_code: str | None = None,
    as_of: str | None = None,
    within_days: int = DUE_SOON_DAYS,
) -> Row:
    """Active models due (or soon due) recalibration, soonest first."""
    day = specs.as_of_day(as_of)
    horizon = specs.require_within_days(within_days)
    due = [
        confidence
        for confidence in _active_confidences(store, plant_code, day.isoformat())
        if int(confidence["days_to_recalibration"]) <= horizon
        or int(confidence["overdue_recalibrations"]) > 0
    ]
    due.sort(key=lambda row: (int(row["days_to_recalibration"]), str(row["model_code"])))
    return {
        "as_of": day.isoformat(),
        "within_days": horizon,
        "due": due,
        "count": len(due),
        "overdue": sum(1 for row in due if row["recalibration_overdue"]),
        "partial": False,
    }


def watchlist(store: Store, as_of: str | None = None) -> Row:
    """Active models with any confidence problem, worst grade first."""
    day = specs.as_of_day(as_of)
    flagged = [
        confidence
        for confidence in _active_confidences(store, None, day.isoformat())
        if confidence["problems"]
    ]
    flagged.sort(
        key=lambda row: (_GRADE_RANK[str(row["grade"])], int(row["days_to_recalibration"]))
    )
    return {"as_of": day.isoformat(), "models": flagged, "count": len(flagged), "partial": False}
