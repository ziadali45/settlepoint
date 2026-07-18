"""Laboratory capacity: benches, instruments and capacity days.

Turnaround promises live in ``lab_sla`` and bench quality checks in
``lab_qa``; this module owns the equipment side of the supply, and
``lab_analysts`` the people side. A resource (instrument or bench)
and a skilled analyst each state a daily sample capacity per method
group, and the effective capacity of a group is the smaller of the
two: an instrument nobody is certified to run, or an analyst with
no instrument, adds nothing. Demand forecasting and utilisation
live in ``lab_capacity_plan``, costing in ``lab_capacity_cost``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, invalid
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
RESOURCE_REGISTRY = entities.Registry("lab_resources", "lab resource", "lab_resource")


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
