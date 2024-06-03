"""Sludge disposal outlets and route pricing.

Outlets (land application, composting, incineration and the other
disposal routes) publish a weekly wet-tonne capacity, a gate fee, a
haul rate and the cake dry-solids band they accept. Costs are exact
integer cents (gate fee plus haul per tonne-kilometre, rounded
half-up once per priced quantity); haul emissions use the stated
factor below so a reader can reproduce every figure. Weekly plan
assignment lives in ``sludge_route_plans``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

HAUL_CO2_KG_PER_TONNE_KM = 0.09
ELIGIBLE_BATCH_STATUSES = ("dewatered", "digested")
_OUTLET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}


def unit_cost_cents(outlet: dict[str, Any]) -> float:
    """Gate plus haul for one wet tonne, before rounding."""
    haul = float(outlet["haul_cents_per_tonne_km"]) * float(outlet["distance_km"])
    return float(outlet["gate_fee_cents_per_wet_tonne"]) + haul


def price(outlet: dict[str, Any], wet_tonnes: float, dry_solids_pct: float) -> dict[str, Any]:
    unit = unit_cost_cents(outlet)
    cost = int(wet_tonnes * unit + 0.5)
    gate = int(wet_tonnes * float(outlet["gate_fee_cents_per_wet_tonne"]) + 0.5)
    dry = wet_tonnes * dry_solids_pct / 100.0
    co2 = wet_tonnes * float(outlet["distance_km"]) * HAUL_CO2_KG_PER_TONNE_KM
    return {
        "wet_tonnes": round(wet_tonnes, 3),
        "dry_tonnes": round(dry, 3),
        "gate_cents": gate,
        "haul_cents": cost - gate,
        "cost_cents": cost,
        "cost_per_wet_tonne_cents": round(unit),
        "cost_per_dry_tonne_cents": round(cost / dry) if dry else None,
        "co2_kg": round(co2, 2),
        "co2_kg_per_dry_tonne": round(co2 / dry, 2) if dry else None,
    }


def create_outlet(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    route: str,
    distance_km: float,
    weekly_capacity_wet_tonnes: float,
    gate_fee_cents_per_wet_tonne: int,
    haul_cents_per_tonne_km: int,
    min_dry_solids_pct: float,
    max_dry_solids_pct: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    route = specs.require_choice(route, specs.DISPOSAL_ROUTES, "route")
    distance = specs.require_non_negative(distance_km, "distance_km")
    capacity = specs.require_positive(weekly_capacity_wet_tonnes, "weekly_capacity_wet_tonnes")
    if gate_fee_cents_per_wet_tonne < 0:
        raise invalid("gate_fee_cents_per_wet_tonne", "must not be negative")
    if haul_cents_per_tonne_km < 0:
        raise invalid("haul_cents_per_tonne_km", "must not be negative")
    low = specs.require_non_negative(min_dry_solids_pct, "min_dry_solids_pct")
    high = specs.require_non_negative(max_dry_solids_pct, "max_dry_solids_pct")
    if high > 100 or low > high:
        raise invalid("dry_solids_pct", "band must satisfy 0 <= min <= max <= 100")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("sludge_outlets", code):
            raise duplicate("sludge outlet", code)
        store.execute(
            "INSERT INTO sludge_outlets (code, plant_code, name, route, distance_km,"
            " weekly_capacity_wet_tonnes, gate_fee_cents_per_wet_tonne,"
            " haul_cents_per_tonne_km, min_dry_solids_pct, max_dry_solids_pct,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                name,
                route,
                distance,
                capacity,
                gate_fee_cents_per_wet_tonne,
                haul_cents_per_tonne_km,
                low,
                high,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sludge_outlet", code, route)
    return get_outlet(store, code)


def get_outlet(store: Store, code: str) -> dict[str, Any]:
    outlet = store.fetch_code("sludge_outlets", "sludge outlet", code)
    return {**outlet, "unit_cost_cents_per_wet_tonne": round(unit_cost_cents(outlet))}


def list_outlets(
    store: Store, plant_code: str | None = None, status: str | None = None, route: str | None = None
) -> list[dict[str, Any]]:
    chosen_route = specs.optional_choice(route, specs.DISPOSAL_ROUTES, "route")
    rows = store.list_rows(
        "sludge_outlets",
        "plant_code, code",
        {
            **specs.code_status_filters(
                "plant_code", plant_code, "plant", status, specs.SLUDGE_OUTLET_STATUSES
            ),
            "route": chosen_route,
        },
    )
    return [get_outlet(store, str(row["code"])) for row in rows]
