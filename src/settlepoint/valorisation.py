"""Washed grit and screenings valorisation: outlets, batches, grading.

Inlet-works solids are a cost when landfilled and a product when
they meet a route's acceptance criteria. Each batch records the
full mass balance and its organic/contamination shares, so grading
and route eligibility are derived, never asserted. Disposal loads
stay in ``screenings`` and grit capture in ``grit``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MATERIALS = ("washed_grit", "screenings", "scum")
ROUTES = ("aggregate_reuse", "compost_feedstock", "energy_recovery", "landfill")
OUTLET_STATUSES = ("active", "suspended", "closed")
BATCH_STATUSES = ("stored", "quarantined", "rejected", "closed")
DISPATCH_STATUSES = ("accepted", "rejected")
OUTLET_TRANSITIONS = {
    "active": ("suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}
BATCH_TRANSITIONS = {
    "stored": ("quarantined", "rejected", "closed"),
    "quarantined": ("stored", "rejected"),
    "rejected": (),
    "closed": (),
}
# Route acceptance per route: (materials, min/max organic %,
# max contamination %, max moisture %) a load must meet at the gate.
ROUTE_CRITERIA: dict[str, tuple[tuple[str, ...], float, float, float, float]] = {
    "aggregate_reuse": (("washed_grit",), 0.0, 5.0, 2.0, 30.0),
    "compost_feedstock": (("screenings", "scum"), 20.0, 100.0, 5.0, 70.0),
    "energy_recovery": (("screenings", "scum"), 30.0, 100.0, 10.0, 60.0),
    "landfill": (MATERIALS, 0.0, 100.0, 100.0, 100.0),
}
OUTLET_REGISTRY = entities.Registry(
    "valorisation_outlets", "valorisation outlet", "valorisation_outlet"
)
BATCH_REGISTRY = entities.Registry(
    "valorisation_batches", "valorisation batch", "valorisation_batch"
)
# Dispatch aggregate fragments shared by outlet, batch and reports;
# ``d`` is the dispatch alias and ``o`` its outlet in every query.
ACCEPTED_TONNES_SQL = (
    "COALESCE(SUM(CASE WHEN d.status = 'accepted' THEN d.wet_tonnes ELSE 0 END), 0)"
)
DIVERTED_TONNES_SQL = (
    "COALESCE(SUM(CASE WHEN d.status = 'accepted' AND o.route <> 'landfill'"
    " THEN d.wet_tonnes ELSE 0 END), 0)"
)
REJECTED_LOADS_SQL = "COALESCE(SUM(CASE WHEN d.status = 'rejected' THEN 1 ELSE 0 END), 0)"


def require_pct(pct_value: float, field_name: str) -> float:
    """A percentage share, refused outside 0-100 rather than clamped."""
    checked = specs.require_non_negative(pct_value, field_name)
    if checked > 100.0:
        raise invalid(field_name, "must be between 0 and 100")
    return checked


def grade_batch(material: str, organic_pct: float, contamination_pct: float) -> str:
    """Quality grade A/B/C/reject from organic and contamination shares.

    Washed grit is graded on both shares (organics are the defect);
    screenings and scum carry organics as their value, so only
    contamination grades them.
    """
    if material == "washed_grit":
        bands = ((3.0, 1.0, "A"), (8.0, 3.0, "B"), (15.0, 8.0, "C"))
        for organic_ceiling, contamination_ceiling, grade in bands:
            if organic_pct <= organic_ceiling and contamination_pct <= contamination_ceiling:
                return grade
        return "reject"
    for contamination_ceiling, grade in ((2.0, "A"), (5.0, "B"), (10.0, "C")):
        if contamination_pct <= contamination_ceiling:
            return grade
    return "reject"


def route_problems(batch: Row, outlet: Row) -> list[str]:
    """Every acceptance rule one batch breaks at one outlet, named."""
    materials, min_organic, max_organic, max_contamination, max_moisture = ROUTE_CRITERIA[
        str(outlet["route"])
    ]
    problems: list[str] = []
    if batch["plant_code"] != outlet["plant_code"]:
        problems.append("plant_mismatch")
    if outlet["status"] != "active":
        problems.append("outlet_not_active")
    if batch["status"] != "stored":
        problems.append("batch_not_stored")
    if batch["material"] not in materials:
        problems.append("material_not_accepted_on_route")
    organic = float(batch["organic_pct"])
    if organic < min_organic:
        problems.append("organic_below_route_minimum")
    if organic > max_organic:
        problems.append("organic_above_route_limit")
    if float(batch["contamination_pct"]) > max_contamination:
        problems.append("contamination_above_route_limit")
    if float(batch["moisture_pct"]) > max_moisture:
        problems.append("moisture_above_route_limit")
    if organic > float(outlet["max_organic_pct"]):
        problems.append("organic_above_outlet_limit")
    if float(batch["contamination_pct"]) > float(outlet["max_contamination_pct"]):
        problems.append("contamination_above_outlet_limit")
    if float(batch["moisture_pct"]) > float(outlet["max_moisture_pct"]):
        problems.append("moisture_above_outlet_limit")
    grade = grade_batch(str(batch["material"]), organic, float(batch["contamination_pct"]))
    if grade == "reject" and outlet["route"] != "landfill":
        problems.append("reject_grade")
    return problems


def check_route(store: Store, batch_code: str, outlet_code: str) -> Row:
    """Eligibility of one batch at one outlet, with the criteria stated."""
    batch = store.fetch_code("valorisation_batches", "valorisation batch", batch_code)
    outlet = store.fetch_code("valorisation_outlets", "valorisation outlet", outlet_code)
    problems = route_problems(batch, outlet)
    materials, min_organic, max_organic, max_contamination, max_moisture = ROUTE_CRITERIA[
        str(outlet["route"])
    ]
    return {
        "batch_code": batch["code"],
        "outlet_code": outlet["code"],
        "route": outlet["route"],
        "material": batch["material"],
        "grade": grade_batch(
            str(batch["material"]), float(batch["organic_pct"]), float(batch["contamination_pct"])
        ),
        "eligible": not problems,
        "problems": problems,
        "route_criteria": {
            "materials": list(materials),
            "min_organic_pct": min_organic,
            "max_organic_pct": max_organic,
            "max_contamination_pct": max_contamination,
            "max_moisture_pct": max_moisture,
        },
        "partial": False,
    }


def create_outlet(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    outlet_name: str,
    outlet_route: str,
    *,
    outlet_distance_km: float = 0.0,
    outlet_monthly_capacity_tonnes: float,
    outlet_max_organic_pct: float = 100.0,
    outlet_max_contamination_pct: float = 100.0,
    outlet_max_moisture_pct: float = 100.0,
    outlet_revenue_per_tonne: str = "0",
    outlet_gate_fee_per_tonne: str = "0",
    outlet_haul_per_tonne_km: str = "0",
    outlet_avoided_landfill_per_tonne: str = "0",
    outlet_contract_start: str | None = None,
    outlet_contract_end: str | None = None,
) -> Row:
    """Register a valorisation outlet contract for one plant."""
    start = (
        specs.parse_date(outlet_contract_start, "contract_start") if outlet_contract_start else None
    )
    end = specs.parse_date(outlet_contract_end, "contract_end") if outlet_contract_end else None
    if start is not None and end is not None and end < start:
        raise invalid("contract_end", "must not precede contract_start")
    ceilings = {
        field: require_pct(value, field)
        for field, value in (
            ("max_organic_pct", outlet_max_organic_pct),
            ("max_contamination_pct", outlet_max_contamination_pct),
            ("max_moisture_pct", outlet_max_moisture_pct),
        )
    }
    prices = {
        column: specs.parse_money_cents(value, field)
        for column, field, value in (
            ("revenue_cents_per_tonne", "revenue_per_tonne", outlet_revenue_per_tonne),
            ("gate_fee_cents_per_tonne", "gate_fee_per_tonne", outlet_gate_fee_per_tonne),
            ("haul_cents_per_tonne_km", "haul_per_tonne_km", outlet_haul_per_tonne_km),
            (
                "avoided_landfill_cents_per_tonne",
                "avoided_landfill_per_tonne",
                outlet_avoided_landfill_per_tonne,
            ),
        )
    }
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        OUTLET_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(outlet_name, "name"),
            "route": specs.require_choice(outlet_route, ROUTES, "route"),
            "status": "active",
            "distance_km": specs.require_non_negative(outlet_distance_km, "distance_km"),
            "monthly_capacity_tonnes": specs.require_positive(
                outlet_monthly_capacity_tonnes, "monthly_capacity_tonnes"
            ),
            **ceilings,
            **prices,
            "contract_start": start.isoformat() if start else None,
            "contract_end": end.isoformat() if end else None,
        },
        get_outlet,
    )


def _outlet_payload(outlet: Row, totals: Row) -> Row:
    formatted_prices = {
        field: specs.format_money(int(outlet[column]))
        for field, column in (
            ("revenue_per_tonne", "revenue_cents_per_tonne"),
            ("gate_fee_per_tonne", "gate_fee_cents_per_tonne"),
            ("haul_per_tonne_km", "haul_cents_per_tonne_km"),
            ("avoided_landfill_per_tonne", "avoided_landfill_cents_per_tonne"),
        )
    }
    return {
        **outlet,
        **formatted_prices,
        "dispatches": int(totals["dispatches"]),
        "accepted_tonnes": round(float(totals["accepted_tonnes"]), 3),
        "rejected_loads": int(totals["rejected_loads"]),
        "net_cents": int(totals["net_cents"]),
        "net_value": specs.format_money(int(totals["net_cents"])),
    }


_OUTLET_TOTALS = (
    "COUNT(d.code) AS dispatches,"
    f" {ACCEPTED_TONNES_SQL} AS accepted_tonnes,"
    f" {REJECTED_LOADS_SQL} AS rejected_loads,"
    " COALESCE(SUM(d.net_cents), 0) AS net_cents"
)


def get_outlet(store: Store, code: str) -> Row:
    """One outlet with lifetime accepted tonnage and net value."""
    outlet = store.fetch_code("valorisation_outlets", "valorisation outlet", code)
    totals = store.query_one_required(
        f"SELECT {_OUTLET_TOTALS} FROM valorisation_dispatches d WHERE d.outlet_code = ?",
        (outlet["code"],),
    )
    return _outlet_payload(outlet, totals)


def list_outlets(
    store: Store, plant_code: str | None = None, status: str | None = None, route: str | None = None
) -> list[Row]:
    """Outlets filtered by plant, status and route, totals in one query."""
    plant = specs.optional_code(plant_code, "plant")
    checked_status = specs.optional_choice(status, OUTLET_STATUSES, "status")
    checked_route = specs.optional_choice(route, ROUTES, "route")
    rows = store.query_all(
        f"SELECT o.*, {_OUTLET_TOTALS} FROM valorisation_outlets o"
        " LEFT JOIN valorisation_dispatches d ON d.outlet_code = o.code"
        " WHERE (? IS NULL OR o.plant_code = ?) AND (? IS NULL OR o.status = ?)"
        " AND (? IS NULL OR o.route = ?) GROUP BY o.code"
        " ORDER BY o.plant_code, o.route, o.code",
        (plant, plant, checked_status, checked_status, checked_route, checked_route),
    )
    return [_outlet_payload(row, row) for row in rows]


set_outlet_status = entities.status_setter(
    OUTLET_REGISTRY, OUTLET_TRANSITIONS, OUTLET_STATUSES, get_outlet
)
