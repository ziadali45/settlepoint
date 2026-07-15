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
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ANALYST_STATUSES = ("active", "leave", "left")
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
