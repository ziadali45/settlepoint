"""Laboratory analysts: registration, skills and shifts.

The people side of laboratory capacity: an analyst states a daily
sample capacity and the method groups they are certified to run,
and shifts roster their time. Benches, instruments and capacity
days live in ``lab_capacity``, which also owns the method-group
vocabulary shared by both sides.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.lab_capacity import require_group
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ANALYST_STATUSES = ("active", "leave", "left")
SHIFT_NAMES = ("day", "swing", "night")
SHIFT_STATUSES = ("rostered", "worked", "absent")
ANALYST_REGISTRY = entities.Registry("lab_analysts", "lab analyst", "lab_analyst")


def create_analyst(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    analyst_name: str,
    analyst_daily_capacity: int,
    *,
    analyst_overtime_per_hour: str = "0",
) -> Row:
    """Register an analyst; skills state which benches they may run."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        ANALYST_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(analyst_name, "name"),
            "status": "active",
            "daily_capacity": specs.require_whole(
                analyst_daily_capacity, "daily_capacity", 1, 100000
            ),
            "overtime_cents_per_hour": specs.parse_money_cents(
                analyst_overtime_per_hour, "overtime_per_hour"
            ),
        },
        get_analyst,
    )


def analyst_skills(store: Store, analyst_code: str) -> list[Row]:
    return store.query_all(
        "SELECT method_group, proficiency, certified_on, expires_on"
        " FROM lab_analyst_skills WHERE analyst_code = ? ORDER BY method_group",
        (analyst_code,),
    )


def get_analyst(store: Store, code: str) -> Row:
    analyst = store.fetch_code("lab_analysts", "lab analyst", code)
    shifts = store.query_one_required(
        "SELECT COUNT(*) AS shifts, COALESCE(SUM(hours), 0) AS shift_hours"
        " FROM lab_shifts WHERE analyst_code = ? AND status <> 'absent'",
        (analyst["code"],),
    )
    return {
        **analyst,
        "overtime_per_hour": specs.format_money(int(analyst["overtime_cents_per_hour"])),
        "skills": analyst_skills(store, str(analyst["code"])),
        "shifts": int(shifts["shifts"]),
        "shift_hours": round(float(shifts["shift_hours"]), 2),
    }


def list_analysts(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    """Analysts with skills, one joined query grouped in memory."""
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.optional_choice(status, ANALYST_STATUSES, "status")
    rows = store.query_all(
        "SELECT a.*, s.method_group AS skill_group, s.proficiency AS skill_proficiency,"
        " s.certified_on AS skill_certified_on, s.expires_on AS skill_expires_on"
        " FROM lab_analysts a LEFT JOIN lab_analyst_skills s ON s.analyst_code = a.code"
        " WHERE (? IS NULL OR a.plant_code = ?) AND (? IS NULL OR a.status = ?)"
        " ORDER BY a.plant_code, a.code, s.method_group",
        (plant, plant, checked, checked),
    )
    analysts: dict[str, Row] = {}
    for row in rows:
        analyst = analysts.setdefault(
            str(row["code"]),
            {key: row[key] for key in row if not key.startswith("skill_")} | {"skills": []},
        )
        if row["skill_group"] is not None:
            analyst["skills"].append(
                {
                    "method_group": row["skill_group"],
                    "proficiency": row["skill_proficiency"],
                    "certified_on": row["skill_certified_on"],
                    "expires_on": row["skill_expires_on"],
                }
            )
    return list(analysts.values())


def set_analyst_skill(
    store: Store,
    actor: str | None,
    analyst_code: str,
    skill_method_group: str,
    skill_proficiency: int,
    skill_certified_on: str,
    *,
    skill_expires_on: str | None = None,
) -> Row:
    """Certify (or recertify) an analyst for one method group."""
    actor = require_actor(actor)
    group = require_group(skill_method_group)
    proficiency = specs.require_whole(skill_proficiency, "proficiency", 1, 3)
    certified = specs.parse_date(skill_certified_on, "certified_on")
    expires = specs.parse_date(skill_expires_on, "expires_on") if skill_expires_on else None
    if expires is not None and expires < certified:
        raise invalid("expires_on", "must not precede certified_on")
    with store.transaction():
        analyst = store.fetch_code("lab_analysts", "lab analyst", analyst_code)
        if analyst["status"] == "left":
            raise conflict("an analyst who has left cannot take new skills")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO lab_analyst_skills (analyst_code, method_group, proficiency,"
            " certified_on, expires_on, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (analyst_code, method_group) DO UPDATE SET"
            " proficiency = excluded.proficiency, certified_on = excluded.certified_on,"
            " expires_on = excluded.expires_on, updated_at = excluded.updated_at",
            (
                analyst["code"],
                group,
                proficiency,
                certified.isoformat(),
                expires.isoformat() if expires else None,
                now,
                now,
            ),
        )
        store.audit(actor, "skill", "lab_analyst", str(analyst["code"]), group)
    return get_analyst(store, str(analyst["code"]))


def record_shift(
    store: Store,
    actor: str | None,
    code: str,
    analyst_code: str,
    shift_date: str,
    shift_name: str,
    shift_hours: float,
    *,
    shift_status: str = "rostered",
) -> Row:
    """Roster one analyst shift; one shift of a name per analyst-day."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(shift_date, "shift_date").isoformat()
    name = specs.require_choice(shift_name, SHIFT_NAMES, "shift_name")
    hours = specs.require_positive_at_most(shift_hours, "hours", 24.0)
    status = specs.require_choice(shift_status, SHIFT_STATUSES, "status")
    with store.transaction():
        analyst = store.fetch_code("lab_analysts", "lab analyst", analyst_code)
        if analyst["status"] == "left":
            raise conflict("an analyst who has left cannot be rostered")
        if store.exists("lab_shifts", code):
            raise duplicate("lab shift", code)
        clash = store.query_one(
            "SELECT code FROM lab_shifts WHERE analyst_code = ?"
            " AND shift_date = ? AND shift_name = ?",
            (analyst["code"], day, name),
        )
        if clash is not None:
            raise conflict(f"analyst already has a {name} shift on {day} ({clash['code']})")
        store.insert_row(
            "lab_shifts",
            {
                "code": code,
                "analyst_code": analyst["code"],
                "shift_date": day,
                "shift_name": name,
                "hours": hours,
                "status": status,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "shift", "lab_analyst", str(analyst["code"]), f"{day} {name}")
    return store.fetch_code("lab_shifts", "lab shift", code)
