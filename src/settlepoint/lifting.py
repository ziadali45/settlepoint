"""Lifting equipment thorough examinations.

Cranes, hoists and slings fail under load, so each item carries a
thorough-examination regime: every six months for equipment that
lifts people or accessories, twelve months otherwise. A failed
examination quarantines the item immediately, and equipment past
its examination date is named as unfit for use until examined.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

PEOPLE_INTERVAL_DAYS = 183
STANDARD_INTERVAL_DAYS = 365


def interval_days(equipment: dict[str, Any]) -> int:
    if equipment["lifts_people"] or equipment["kind"] in ("sling", "shackle"):
        return PEOPLE_INTERVAL_DAYS
    return STANDARD_INTERVAL_DAYS


def create_equipment(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    safe_working_load_kg: float,
    *,
    lifts_people: bool = False,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.LIFTING_KINDS, "kind")
    swl = specs.require_positive(safe_working_load_kg, "safe_working_load_kg")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("lifting_equipment", code):
            raise duplicate("lifting equipment", code)
        store.execute(
            "INSERT INTO lifting_equipment (code, plant_code, name, kind,"
            " safe_working_load_kg, lifts_people, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                swl,
                int(lifts_people),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "lifting_equipment", code, name)
    return get_equipment(store, code)


def get_equipment(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("lifting_equipment", "lifting equipment", code)


def list_equipment(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_rows(
        "lifting_equipment",
        "plant_code, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, specs.LIFTING_STATUSES, "status"),
        },
    )


def record_examination(
    store: Store,
    actor: str | None,
    code: str,
    equipment_code: str,
    examined_on: str,
    examiner: str,
    result: str,
    *,
    defects: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    examiner = specs.require_text(examiner, "examiner")
    result = specs.require_choice(result, specs.EXAMINATION_RESULTS, "result")
    day = specs.parse_date(examined_on, "examined_on")
    if result != "pass" and not defects.strip():
        raise conflict("defects must be recorded for a non-pass examination")
    with store.transaction():
        equipment = get_equipment(store, equipment_code)
        if equipment["status"] == "retired":
            raise conflict(f"equipment {equipment['code']} is retired")
        if store.exists("lifting_examinations", code):
            raise duplicate("lifting examination", code)
        next_due = day + timedelta(days=interval_days(equipment))
        store.execute(
            "INSERT INTO lifting_examinations (code, equipment_code, examined_on,"
            " examiner, result, defects, next_due_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                equipment["code"],
                day.isoformat(),
                examiner,
                result,
                defects.strip(),
                next_due.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        if result == "fail":
            store.execute(
                "UPDATE lifting_equipment SET status = 'quarantined' WHERE code = ?",
                (equipment["code"],),
            )
        elif equipment["status"] == "quarantined":
            store.execute(
                "UPDATE lifting_equipment SET status = 'in_service' WHERE code = ?",
                (equipment["code"],),
            )
        store.audit(actor, "examine", "lifting_equipment", str(equipment["code"]), result)
    return store.fetch_code("lifting_examinations", "lifting examination", code)


def lifting_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Examination currency per item; overdue means unfit for use."""
    reference = specs.as_of_day(as_of)
    entries = []
    for equipment in list_equipment(store, plant_code):
        if equipment["status"] == "retired":
            continue
        latest = store.query_one(
            "SELECT examined_on, result, next_due_on FROM lifting_examinations"
            " WHERE equipment_code = ? ORDER BY examined_on DESC, code DESC LIMIT 1",
            (equipment["code"],),
        )
        if latest is None:
            entries.append(
                {
                    **equipment,
                    "last_examined_on": None,
                    "next_due_on": None,
                    "overdue": True,
                    "fit_for_use": False,
                }
            )
            continue
        due = specs.parse_date(str(latest["next_due_on"]), "next_due_on")
        overdue = reference > due
        entries.append(
            {
                **equipment,
                "last_examined_on": latest["examined_on"],
                "last_result": latest["result"],
                "next_due_on": latest["next_due_on"],
                "days_overdue": max(0, (reference - due).days),
                "overdue": overdue,
                "fit_for_use": not overdue and equipment["status"] == "in_service",
            }
        )
    return {
        "plant_code": specs.optional_code(plant_code, "plant"),
        "as_of": reference.isoformat(),
        "equipment": entries,
        "overdue": [e["code"] for e in entries if e["overdue"]],
        "unfit": [e["code"] for e in entries if not e["fit_for_use"]],
        "partial": not entries,
    }
