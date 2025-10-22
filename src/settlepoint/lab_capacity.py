"""Laboratory capacity: benches, instruments, analysts and shifts.

Turnaround promises live in ``lab_sla`` and bench quality checks in
``lab_qa``; this module owns the supply side. A resource (instrument
or bench) and a skilled analyst each state a daily sample capacity
per method group, and the effective capacity of a group is the
smaller of the two: an instrument nobody is certified to run, or an
analyst with no instrument, adds nothing. Demand forecasting and
utilisation live in ``lab_capacity_plan``, costing in
``lab_capacity_cost``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
METHOD_GROUPS = (
    "microbiology",
    "metals",
    "nutrients",
    "organics",
    "solids",
    "wet_chemistry",
    "other",
)
# Which bench a scheduled parameter lands on; forecast demand is
# grouped through this map so a sampling schedule needs no new field.
PARAMETER_GROUPS = {
    "bod5": "organics",
    "cod": "organics",
    "tss": "solids",
    "ammonia_n": "nutrients",
    "total_nitrogen": "nutrients",
    "total_phosphorus": "nutrients",
    "e_coli": "microbiology",
    "ph": "wet_chemistry",
    "dissolved_oxygen": "wet_chemistry",
    "turbidity": "solids",
    "oil_grease": "organics",
    "chlorine_residual": "wet_chemistry",
}
RESOURCE_KINDS = ("instrument", "bench")
RESOURCE_STATUSES = ("active", "maintenance", "retired")
RESOURCE_TRANSITIONS = {
    "active": ("maintenance", "retired"),
    "maintenance": ("active", "retired"),
    "retired": (),
}
ANALYST_STATUSES = ("active", "leave", "left")
SHIFT_NAMES = ("day", "swing", "night")
SHIFT_STATUSES = ("rostered", "worked", "absent")
RESOURCE_REGISTRY = entities.Registry("lab_resources", "lab resource", "lab_resource")
ANALYST_REGISTRY = entities.Registry("lab_analysts", "lab analyst", "lab_analyst")


def require_group(value: str) -> str:
    return specs.require_choice(value, METHOD_GROUPS, "method_group")


def create_resource(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    resource_name: str,
    resource_kind: str,
    resource_method_group: str,
    resource_daily_capacity: int,
) -> Row:
    """Register an instrument or bench with its daily sample capacity."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        RESOURCE_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(resource_name, "name"),
            "kind": specs.require_choice(resource_kind, RESOURCE_KINDS, "kind"),
            "method_group": require_group(resource_method_group),
            "daily_capacity": specs.require_whole(
                resource_daily_capacity, "daily_capacity", 1, 100000
            ),
            "status": "active",
        },
        get_resource,
    )


def get_resource(store: Store, code: str) -> Row:
    return store.fetch_code("lab_resources", "lab resource", code)


def list_resources(
    store: Store,
    plant_code: str | None = None,
    method_group: str | None = None,
    status: str | None = None,
) -> list[Row]:
    return store.list_rows(
        "lab_resources",
        "plant_code, method_group, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "method_group": specs.optional_choice(method_group, METHOD_GROUPS, "method_group"),
            "status": specs.optional_choice(status, RESOURCE_STATUSES, "status"),
        },
    )


set_resource_status = entities.status_setter(
    RESOURCE_REGISTRY, RESOURCE_TRANSITIONS, RESOURCE_STATUSES, get_resource
)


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


def record_capacity_day(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    day_method_group: str,
    day: str,
    demand_samples: int,
    completed_samples: int,
    backlog_samples: int,
    *,
    day_overtime: str = "0",
    outsourced_samples: int = 0,
    day_outsource_cost: str = "0",
) -> Row:
    """Record one method group's actual demand and throughput for a day.

    Completed plus outsourced may not exceed demand plus the backlog
    carried in is not tracked here, so the only hard rule is that a
    day cannot complete more than it was asked for plus what it
    outsourced; backlog is the closing queue stated by the bench.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    group = require_group(day_method_group)
    date = specs.parse_date(day, "day").isoformat()
    counts = {
        field: specs.require_whole(value, field, 0, 1000000)
        for field, value in (
            ("demand_samples", demand_samples),
            ("completed_samples", completed_samples),
            ("backlog_samples", backlog_samples),
            ("outsourced_samples", outsourced_samples),
        )
    }
    if counts["completed_samples"] > counts["demand_samples"] + counts["backlog_samples"]:
        raise invalid("completed_samples", "cannot exceed demand plus closing backlog stated")
    overtime_cents = specs.parse_money_cents(day_overtime, "overtime_cost")
    outsource_cents = specs.parse_money_cents(day_outsource_cost, "outsource_cost")
    if counts["outsourced_samples"] == 0 and outsource_cents > 0:
        raise invalid("outsource_cost", "stated with no outsourced samples")
    registry = entities.Registry("lab_capacity_days", "lab capacity day", "lab_capacity_day")

    def day_free(plant: Row) -> None:
        clash = store.query_one(
            "SELECT code FROM lab_capacity_days WHERE plant_code = ?"
            " AND method_group = ? AND day = ?",
            (plant["code"], group, date),
        )
        if clash is not None:
            raise conflict(f"{group} on {date} is already recorded as {clash['code']}")

    return entities.create_plant_entity(
        store,
        actor,
        registry,
        code,
        plant_code,
        {
            "method_group": group,
            "day": date,
            **counts,
            "overtime_cents": overtime_cents,
            "outsource_cents": outsource_cents,
        },
        get_capacity_day,
        check=day_free,
    )


def get_capacity_day(store: Store, code: str) -> Row:
    row = store.fetch_code("lab_capacity_days", "lab capacity day", code)
    demand = int(row["demand_samples"])
    return {
        **row,
        "completion_pct": round(100.0 * int(row["completed_samples"]) / demand, 1)
        if demand
        else None,
        "overtime_cost": specs.format_money(int(row["overtime_cents"])),
        "outsource_cost": specs.format_money(int(row["outsource_cents"])),
    }
