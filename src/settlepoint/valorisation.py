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
from settlepoint.store import Store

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
