"""Carbon budgets and the abatement project register.

A budget is one plant's ceiling for one calendar year, optionally
against a stated baseline year figure so the reduction ambition is
explicit rather than implied. An abatement project states what it
costs, what it should save each year in kilograms and cents, and
then collects realised monthly savings once it is running; payback
is computed from those stated figures, never from a hidden price
of carbon. Variance against actual emissions lives in
``carbon_ledger``, which owns the measured side.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
BUDGET_STATUSES = ("draft", "active", "closed")
BUDGET_TRANSITIONS = {"draft": ("active", "closed"), "active": ("closed",), "closed": ()}
PROJECT_CATEGORIES = (
    "energy_efficiency",
    "generation",
    "fuel_switch",
    "process",
    "chemical",
    "other",
)
PROJECT_STATUSES = ("proposed", "approved", "in_progress", "complete", "cancelled")
PROJECT_TRANSITIONS = {
    "proposed": ("approved", "cancelled"),
    "approved": ("in_progress", "cancelled"),
    "in_progress": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
BUDGET_REGISTRY = entities.Registry("carbon_budgets", "carbon budget", "carbon_budget")
PROJECT_REGISTRY = entities.Registry("abatement_projects", "abatement project", "abatement_project")


def create_budget(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    budget_year: int,
    budget_kg: float,
    *,
    budget_baseline_kg: float | None = None,
) -> Row:
    """Open a draft annual budget; one budget per plant and year."""
    year = specs.require_whole(budget_year, "budget_year", 2000, 2100)
    ceiling = specs.require_positive(budget_kg, "budget_kg")
    baseline = (
        specs.require_positive(budget_baseline_kg, "baseline_kg")
        if budget_baseline_kg is not None
        else None
    )

    def year_free(plant: Row) -> None:
        clash = store.query_one(
            "SELECT code FROM carbon_budgets WHERE plant_code = ? AND budget_year = ?",
            (plant["code"], year),
        )
        if clash is not None:
            raise conflict(f"{plant['code']} already has a {year} budget ({clash['code']})")

    return entities.create_plant_entity(
        store,
        require_actor(actor),
        BUDGET_REGISTRY,
        specs.require_code(code),
        plant_code,
        {"budget_year": year, "budget_kg": ceiling, "baseline_kg": baseline, "status": "draft"},
        get_budget,
        check=year_free,
    )


def get_budget(store: Store, code: str) -> Row:
    return _dress_budget(store.fetch_code("carbon_budgets", "carbon budget", code))


def _dress_budget(budget: Row) -> Row:
    baseline = budget["baseline_kg"]
    return {
        **budget,
        "reduction_vs_baseline_pct": (
            round(100.0 * (float(baseline) - float(budget["budget_kg"])) / float(baseline), 2)
            if baseline
            else None
        ),
    }


def list_budgets(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    budget_year: int | None = None,
) -> list[Row]:
    rows = store.list_rows(
        "carbon_budgets",
        "plant_code, budget_year, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, BUDGET_STATUSES, "status"),
            "budget_year": (
                specs.require_whole(budget_year, "budget_year", 2000, 2100)
                if budget_year is not None
                else None
            ),
        },
    )
    return [_dress_budget(row) for row in rows]


set_budget_status = entities.status_setter(
    BUDGET_REGISTRY, BUDGET_TRANSITIONS, BUDGET_STATUSES, get_budget
)
