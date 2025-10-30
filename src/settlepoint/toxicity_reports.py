"""Summary, trend, compare, compliance and watchlist for WET tests.

Aggregates only: every verdict comes from
``toxicity_evaluation`` and every payload restates the limit
basis and model, flagging partial data instead of presenting a
thin or invalid sample as a clean bill of health.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from settlepoint import entity_shapes, plants, ranking, specs, toxicity, toxicity_retests
from settlepoint.store import Store
from settlepoint.toxicity_evaluation import evaluated_tests

Row = dict[str, Any]


def _units(evaluations: list[Row]) -> list[float]:
    return ranking.optional_values(evaluations, "toxic_units")


def _exceedances(evaluations: list[Row]) -> list[Row]:
    return [e for e in evaluations if "toxic_units_above_limit" in e["problems"]]


def _constants() -> Row:
    return {
        "model": toxicity.MODEL,
        "watch_fraction_of_limit": toxicity.WATCH_FRACTION,
        "significance_inhibition_pct": toxicity.SIGNIFICANCE_INHIBITION_PCT,
        "control_cv_max_pct": toxicity.CONTROL_CV_MAX_PCT,
    }


def toxicity_summary(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Valid/invalid tests, toxic units and exceedances for a plant."""
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    evaluations = evaluated_tests(store, None, str(plant["code"]), start, end)
    valid = [e for e in evaluations if e["valid"] and not e["partial"]]
    units = _units(valid)
    retests = toxicity_retests.list_retests(store, str(plant["code"]))
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "programmes": len(toxicity.list_programmes(store, str(plant["code"]))),
        "tests": len(evaluations),
        "valid_tests": len(valid),
        "invalid_tests": sum(1 for e in evaluations if not e["valid"]),
        "partial_tests": sum(1 for e in evaluations if e["partial"]),
        "exceedance_tests": len(_exceedances(evaluations)),
        "mean_toxic_units": ranking.mean(units, 4),
        "max_toxic_units": round(max(units), 4) if units else None,
        "open_retests": sum(1 for r in retests if r["status"] in ("open", "scheduled")),
        **_constants(),
        "partial": not valid,
    }


def toxicity_trend(store: Store, plant_code: str) -> Row:
    """Monthly test counts and toxic units for one plant."""
    plant = plants.get_plant(store, plant_code)
    evaluations = evaluated_tests(store, None, str(plant["code"]))
    months = []
    for month, rows in ranking.monthly_groups(evaluations, "sampled_on"):
        valid = [e for e in rows if e["valid"] and not e["partial"]]
        units = _units(valid)
        months.append(
            {
                "month": month,
                "tests": len(rows),
                "valid_tests": len(valid),
                "invalid_tests": sum(1 for e in rows if not e["valid"]),
                "exceedance_tests": len(_exceedances(rows)),
                "mean_toxic_units": ranking.mean(units, 4),
                "max_toxic_units": round(max(units), 4) if units else None,
            }
        )
    return {"plant_code": plant["code"], "months": months, **_constants(), "partial": not months}


def toxicity_compare(store: Store, since: str, until: str) -> Row:
    """Rank plants by maximum toxic units, lowest first."""
    result = ranking.compare_plants(
        store,
        since,
        until,
        toxicity_summary,
        "max_toxic_units",
        "best_plant",
        higher_is_better=False,
    )
    return {**result, **_constants()}


def programme_compliance(store: Store, programme_code: str, as_of: str | None = None) -> Row:
    """Latest valid verdict plus exceedance history for a programme."""
    reference = specs.as_of_day(as_of)
    programme = toxicity.get_programme(store, programme_code)
    evaluations = [
        e
        for e in evaluated_tests(store, str(programme["code"]))
        if str(e["sampled_on"]) <= reference.isoformat()
    ]
    valid = [e for e in evaluations if e["valid"] and not e["partial"]]
    latest_valid = valid[-1] if valid else None
    units = _units(valid)
    exceedances = _exceedances(evaluations)
    return {
        "programme_code": programme["code"],
        "plant_code": programme["plant_code"],
        "species": programme["species"],
        "test_kind": programme["test_kind"],
        "endpoint": programme["endpoint"],
        "status": programme["status"],
        "as_of": reference.isoformat(),
        "tu_limit": float(programme["tu_limit"]),
        "control_min_survival_pct": float(programme["control_min_survival_pct"]),
        "tests": len(evaluations),
        "valid_tests": len(valid),
        "invalid_tests": sum(1 for e in evaluations if not e["valid"]),
        "exceedance_tests": len(exceedances),
        "exceedance_rate_pct": ranking.pct(len(exceedances), len(valid), 2),
        "mean_toxic_units": ranking.mean(units, 4),
        "max_toxic_units": round(max(units), 4) if units else None,
        "latest_valid_test": latest_valid["test_code"] if latest_valid else None,
        "latest_sampled_on": latest_valid["sampled_on"] if latest_valid else None,
        "latest_toxic_units": latest_valid["toxic_units"] if latest_valid else None,
        "latest_tu_fraction_of_limit": (
            latest_valid["tu_fraction_of_limit"] if latest_valid else None
        ),
        "compliant": bool(latest_valid and latest_valid["compliant"]),
        **_constants(),
        "partial": latest_valid is None,
    }


def programme_history(store: Store, programme_code: str) -> Row:
    """Every evaluated test for one programme, oldest first."""
    programme = toxicity.get_programme(store, programme_code)
    evaluations = evaluated_tests(store, str(programme["code"]))
    entries = [
        {
            "test_code": e["test_code"],
            "sampled_on": e["sampled_on"],
            "valid": e["valid"],
            "partial": e["partial"],
            "compliant": e["compliant"],
            "toxic_units": e["toxic_units"],
            "tu_limit": e["tu_limit"],
            "tu_fraction_of_limit": e["tu_fraction_of_limit"],
            "noec_pct": e["noec_pct"],
            "loec_pct": e["loec_pct"],
            "problems": e["problems"],
        }
        for e in evaluations
    ]
    return {
        "programme_code": programme["code"],
        "plant_code": programme["plant_code"],
        "test_kind": programme["test_kind"],
        "endpoint": programme["endpoint"],
        "tu_limit": float(programme["tu_limit"]),
        "tests": entries,
        **_constants(),
        "partial": not entries,
    }


def _filtered_evaluations(
    store: Store,
    plant_code: str | None,
    since: str | None,
    until: str | None,
    keep: Callable[[Row], bool],
) -> Row:
    evaluations = evaluated_tests(store, None, plant_code, since, until)
    entries = [e for e in evaluations if keep(e)]
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "since": since,
        "until": until,
        "tests": entries,
        "count": len(entries),
        **_constants(),
        "partial": False,
    }


def exceedance_tests(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> Row:
    """Tests whose toxic units exceeded their programme limit."""
    return _filtered_evaluations(
        store, plant_code, since, until, lambda e: "toxic_units_above_limit" in e["problems"]
    )


def invalid_tests(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> Row:
    """Tests invalidated by the stated quality criteria."""
    return _filtered_evaluations(store, plant_code, since, until, lambda e: not e["valid"])


def _programme_state(store: Store) -> list[Row]:
    """Active programmes with latest valid/invalid test facts."""
    evaluations = evaluated_tests(store)
    by_programme: dict[str, list[Row]] = {}
    for evaluation in evaluations:
        by_programme.setdefault(str(evaluation["programme_code"]), []).append(evaluation)
    retests = toxicity_retests.list_retests(store)
    states = []
    for programme in toxicity.list_programmes(store, None, "active"):
        rows = by_programme.get(str(programme["code"]), [])
        valid = [e for e in rows if e["valid"] and not e["partial"]]
        latest_valid = valid[-1] if valid else None
        latest = rows[-1] if rows else None
        next_due = None
        if latest_valid is not None:
            sampled = specs.parse_date(str(latest_valid["sampled_on"]), "sampled_on")
            next_due = (sampled + timedelta(days=int(programme["interval_days"]))).isoformat()
        open_retests = [
            str(r["code"])
            for r in retests
            if r["programme_code"] == programme["code"] and r["status"] in ("open", "scheduled")
        ]
        states.append(
            {
                **programme,
                "latest_valid_test": latest_valid["test_code"] if latest_valid else None,
                "latest_valid_sampled_on": (latest_valid["sampled_on"] if latest_valid else None),
                "latest_toxic_units": latest_valid["toxic_units"] if latest_valid else None,
                "latest_tu_fraction_of_limit": (
                    latest_valid["tu_fraction_of_limit"] if latest_valid else None
                ),
                "latest_test_invalid": bool(latest and not latest["valid"]),
                "next_due_on": next_due,
                "open_retests": open_retests,
            }
        )
    return states


def due_programmes(
    store: Store, plant_code: str | None = None, as_of: str | None = None, within_days: int = 30
) -> Row:
    """Active programmes overdue or due soon for a valid test.

    The clock runs from the latest valid test, so an invalid
    test never resets the programme interval.
    """
    plant = specs.optional_code(plant_code, "plant")
    states = [
        state for state in _programme_state(store) if plant is None or state["plant_code"] == plant
    ]
    result = entity_shapes.due_list(
        states,
        skip_status="retired",
        due_key="next_due_on",
        never_state="never_validly_tested",
        as_of=as_of,
        within_days=within_days,
    )
    return {**result, "plant_code": plant, **_constants()}


def toxicity_watchlist(store: Store, as_of: str | None = None) -> Row:
    """Programmes near their TU limit, invalid, overdue or retesting.

    A programme watches when its latest valid toxic units reach
    the stated 80% of its limit, its latest test was invalid,
    its next valid test is overdue (or never happened), or a
    retest is still open.
    """
    reference = specs.as_of_day(as_of)
    states = _programme_state(store)
    entries = []
    for state in states:
        reasons = []
        fraction = state["latest_tu_fraction_of_limit"]
        if fraction is not None and float(fraction) >= toxicity.WATCH_FRACTION:
            reasons.append("toxic_units_near_or_above_limit")
        if state["latest_test_invalid"]:
            reasons.append("latest_test_invalid")
        if state["next_due_on"] is None:
            reasons.append("never_validly_tested")
        elif str(state["next_due_on"]) < reference.isoformat():
            reasons.append("programme_test_overdue")
        if state["open_retests"]:
            reasons.append("open_retest")
        if reasons:
            entries.append(
                {
                    "programme_code": state["code"],
                    "plant_code": state["plant_code"],
                    "species": state["species"],
                    "test_kind": state["test_kind"],
                    "endpoint": state["endpoint"],
                    "tu_limit": float(state["tu_limit"]),
                    "latest_valid_test": state["latest_valid_test"],
                    "latest_valid_sampled_on": state["latest_valid_sampled_on"],
                    "latest_toxic_units": state["latest_toxic_units"],
                    "latest_tu_fraction_of_limit": fraction,
                    "next_due_on": state["next_due_on"],
                    "open_retests": state["open_retests"],
                    "reasons": reasons,
                }
            )
    entries.sort(
        key=lambda e: (-(float(e["latest_tu_fraction_of_limit"] or 0.0)), str(e["programme_code"]))
    )
    return {
        "as_of": reference.isoformat(),
        "programmes": entries,
        **_constants(),
        "partial": not states or any(s["latest_valid_test"] is None for s in states),
    }
