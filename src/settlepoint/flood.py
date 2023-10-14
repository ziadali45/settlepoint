"""Flood defences: crest levels, freeboard and inspection currency.

A works beside a river is protected by the lowest point of its
defence, not the average. Each defence records crest level against
the design flood level; freeboard below the stated minimum, poor
condition, or an inspection older than a year puts it on the risk
list, and the plant verdict is set by its weakest defence.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

MIN_FREEBOARD_M = 0.3
INSPECTION_INTERVAL_DAYS = 365


def _assess(row: dict[str, Any], reference: Any) -> dict[str, Any]:
    freeboard = float(row["crest_level_m"]) - float(row["design_flood_level_m"])
    problems = []
    if freeboard < 0:
        problems.append("below_design_flood_level")
    elif freeboard < MIN_FREEBOARD_M:
        problems.append("low_freeboard")
    if int(row["condition_grade"]) >= 4:
        problems.append("poor_condition")
    inspected = row["last_inspected_on"]
    if inspected is None:
        problems.append("never_inspected")
        days_since = None
    else:
        days_since = (reference - specs.parse_date(str(inspected), "last_inspected_on")).days
        if days_since > INSPECTION_INTERVAL_DAYS:
            problems.append("inspection_overdue")
    return {
        **row,
        "freeboard_m": round(freeboard, 3),
        "days_since_inspection": days_since,
        "problems": problems,
        "at_risk": bool(problems),
    }


def create_defence(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    crest_level_m: float,
    design_flood_level_m: float,
    *,
    condition_grade: int = 3,
    last_inspected_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.FLOOD_DEFENCE_KINDS, "kind")
    if isinstance(condition_grade, bool) or not isinstance(condition_grade, int):
        raise invalid("condition_grade", "must be a whole number from 1 to 5")
    if condition_grade < 1 or condition_grade > 5:
        raise invalid("condition_grade", "must be between 1 and 5")
    inspected = (
        specs.parse_date(last_inspected_on, "last_inspected_on").isoformat()
        if last_inspected_on
        else None
    )
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("flood_defences", code):
            raise duplicate("flood defence", code)
        store.execute(
            "INSERT INTO flood_defences (code, plant_code, name, kind, crest_level_m,"
            " design_flood_level_m, condition_grade, last_inspected_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                crest_level_m,
                design_flood_level_m,
                condition_grade,
                inspected,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "flood_defence", code, name)
    return get_defence(store, code)


def get_defence(store: Store, code: str, as_of: str | None = None) -> dict[str, Any]:
    row = store.fetch_code("flood_defences", "flood defence", code)
    return _assess(row, specs.as_of_day(as_of))


def list_defences(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> list[dict[str, Any]]:
    reference = specs.as_of_day(as_of)
    rows = store.list_rows(
        "flood_defences",
        "plant_code, code",
        {"plant_code": specs.optional_code(plant_code, "plant")},
    )
    return [_assess(row, reference) for row in rows]


def inspect_defence(
    store: Store,
    actor: str | None,
    code: str,
    inspected_on: str,
    *,
    condition_grade: int | None = None,
    crest_level_m: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(inspected_on, "inspected_on").isoformat()
    if condition_grade is not None and not 1 <= condition_grade <= 5:
        raise invalid("condition_grade", "must be between 1 and 5")
    with store.transaction():
        defence = store.fetch_code("flood_defences", "flood defence", code)
        store.execute(
            "UPDATE flood_defences SET last_inspected_on = ?,"
            " condition_grade = COALESCE(?, condition_grade),"
            " crest_level_m = COALESCE(?, crest_level_m) WHERE code = ?",
            (day, condition_grade, crest_level_m, defence["code"]),
        )
        store.audit(actor, "inspect", "flood_defence", str(defence["code"]), day)
    return get_defence(store, code, day)


def flood_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Weakest defence per plant and the at-risk list."""
    reference = specs.as_of_day(as_of)
    defences = list_defences(store, plant_code, reference.isoformat())
    by_plant: dict[str, list[dict[str, Any]]] = {}
    for defence in defences:
        by_plant.setdefault(str(defence["plant_code"]), []).append(defence)
    plants_summary = []
    for plant, items in sorted(by_plant.items()):
        weakest = min(items, key=lambda item: float(item["freeboard_m"]))
        plants_summary.append(
            {
                "plant_code": plant,
                "defences": len(items),
                "weakest_defence": weakest["code"],
                "min_freeboard_m": weakest["freeboard_m"],
                "at_risk": [item["code"] for item in items if item["at_risk"]],
            }
        )
    return {
        "as_of": reference.isoformat(),
        "min_freeboard_m": MIN_FREEBOARD_M,
        "defences": defences,
        "plants": plants_summary,
        "at_risk": [d["code"] for d in defences if d["at_risk"]],
        "partial": not defences,
    }
