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

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import plants, sludge, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

HAUL_CO2_KG_PER_TONNE_KM = 0.09
ELIGIBLE_BATCH_STATUSES = ("dewatered", "digested")
_OUTLET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}


def unit_cost_cents(outlet: dict[str, Any]) -> Decimal:
    """Gate plus haul for one wet tonne, before rounding.

    Decimal on the distance's decimal spelling, like every other
    money path: binary-float multiplication lands a half cent
    low on quantities such as 1.005 tonnes at 100 cents.
    """
    haul = Decimal(int(outlet["haul_cents_per_tonne_km"])) * Decimal(str(outlet["distance_km"]))
    return Decimal(int(outlet["gate_fee_cents_per_wet_tonne"])) + haul


def _cents(amount: Decimal) -> int:
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def price(outlet: dict[str, Any], wet_tonnes: float, dry_solids_pct: float) -> dict[str, Any]:
    unit = unit_cost_cents(outlet)
    wet = Decimal(str(wet_tonnes))
    cost = _cents(wet * unit)
    gate = _cents(wet * Decimal(int(outlet["gate_fee_cents_per_wet_tonne"])))
    dry = wet_tonnes * dry_solids_pct / 100.0
    co2 = wet_tonnes * float(outlet["distance_km"]) * HAUL_CO2_KG_PER_TONNE_KM
    return {
        "wet_tonnes": round(wet_tonnes, 3),
        "dry_tonnes": round(dry, 3),
        "gate_cents": gate,
        "haul_cents": cost - gate,
        "cost_cents": cost,
        "cost_per_wet_tonne_cents": _cents(unit),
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


def _dress_outlet(outlet: dict[str, Any]) -> dict[str, Any]:
    return {**outlet, "unit_cost_cents_per_wet_tonne": _cents(unit_cost_cents(outlet))}


def get_outlet(store: Store, code: str) -> dict[str, Any]:
    return _dress_outlet(store.fetch_code("sludge_outlets", "sludge outlet", code))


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
    # Rows already carry every column; dressing is pure arithmetic,
    # so the list never re-queries per outlet.
    return [_dress_outlet(row) for row in rows]


def set_outlet_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.SLUDGE_OUTLET_STATUSES, "status")
    with store.transaction():
        outlet = store.fetch_code("sludge_outlets", "sludge outlet", code)
        specs.require_transition(
            "sludge outlet", _OUTLET_TRANSITIONS, str(outlet["status"]), target
        )
        if target != "active":
            booked = store.query_one_required(
                "SELECT COUNT(*) AS n FROM sludge_route_allocations a"
                " JOIN sludge_route_plans p ON p.code = a.plan_code"
                " WHERE a.outlet_code = ? AND p.status = 'confirmed'"
                " AND a.actual_wet_tonnes IS NULL",
                (outlet["code"],),
            )
            if int(booked["n"]):
                raise conflict(f"outlet has {booked['n']} undelivered confirmed allocations")
        store.execute(
            "UPDATE sludge_outlets SET status = ? WHERE code = ?", (target, outlet["code"])
        )
        store.audit(actor, "status", "sludge_outlet", str(outlet["code"]), target)
    return get_outlet(store, str(outlet["code"]))


def feasibility(batch: dict[str, Any], outlet: dict[str, Any]) -> list[str]:
    """Why an outlet cannot take a batch; empty means it can."""
    reasons: list[str] = []
    if outlet["plant_code"] != batch["plant_code"]:
        reasons.append("different_plant")
    if outlet["status"] != "active":
        reasons.append(f"outlet_{outlet['status']}")
    cake = float(batch["dry_solids_pct"])
    if cake < float(outlet["min_dry_solids_pct"]):
        reasons.append("cake_too_wet")
    if cake > float(outlet["max_dry_solids_pct"]):
        reasons.append("cake_too_dry")
    if batch["status"] not in ELIGIBLE_BATCH_STATUSES:
        reasons.append(f"batch_{batch['status']}")
    return reasons


def quote_route(
    store: Store, batch_code: str, outlet_code: str, wet_tonnes: float | None = None
) -> dict[str, Any]:
    """Price one batch (or part of it) at one outlet, feasibility first."""
    batch = sludge.get_sludge_batch(store, batch_code)
    outlet = get_outlet(store, outlet_code)
    wet = (
        float(batch["wet_tonnes"])
        if wet_tonnes is None
        else specs.require_positive(wet_tonnes, "wet_tonnes")
    )
    if wet > float(batch["wet_tonnes"]):
        raise invalid("wet_tonnes", "exceeds the batch wet tonnage")
    reasons = feasibility(batch, outlet)
    return {
        "batch_code": batch["code"],
        "outlet_code": outlet["code"],
        "route": outlet["route"],
        "distance_km": outlet["distance_km"],
        "feasible": not reasons,
        "reasons": reasons,
        **price(outlet, wet, float(batch["dry_solids_pct"])),
        "partial": bool(reasons),
    }


def route_alternatives(store: Store, batch_code: str) -> dict[str, Any]:
    """Every outlet at the batch's plant, cheapest feasible first."""
    batch = sludge.get_sludge_batch(store, batch_code)
    options: list[dict[str, Any]] = []
    for outlet in list_outlets(store, str(batch["plant_code"])):
        reasons = feasibility(batch, outlet)
        options.append(
            {
                "outlet_code": outlet["code"],
                "route": outlet["route"],
                "distance_km": outlet["distance_km"],
                "weekly_capacity_wet_tonnes": outlet["weekly_capacity_wet_tonnes"],
                "feasible": not reasons,
                "reasons": reasons,
                **price(outlet, float(batch["wet_tonnes"]), float(batch["dry_solids_pct"])),
            }
        )
    options.sort(key=lambda row: (not row["feasible"], row["cost_cents"], row["outlet_code"]))
    feasible = [row for row in options if row["feasible"]]
    return {
        "batch_code": batch["code"],
        "plant_code": batch["plant_code"],
        "options": options,
        "cheapest_outlet": feasible[0]["outlet_code"] if feasible else None,
        "partial": not feasible,
    }
