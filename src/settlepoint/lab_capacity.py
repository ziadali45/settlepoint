"""Laboratory capacity: benches, instruments, analysts and shifts.

Turnaround promises live in ``lab_sla`` and bench quality checks in
``lab_qa``; this module owns the supply side. A resource (instrument
or bench) and a skilled analyst each state a daily sample capacity
per method group, and the effective capacity of a group is the
smaller of the two: an instrument nobody is certified to run, or an
analyst with no instrument, adds nothing. Demand forecasting,
utilisation and costing live in ``lab_capacity_plan``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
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
