"""Abatement project register for carbon accounting.

A project states what it costs and what it should save each year
in kilograms and cents; payback is computed from those stated
figures, never from a hidden price of carbon. Budgets and
realised monthly savings live in ``carbon_planning``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.entities import Registry, create_plant_entity
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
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
PROJECT_REGISTRY = Registry("abatement_projects", "abatement project", "abatement_project")


def create_project(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    project_category: str,
    project_expected_kg_per_year: float,
    *,
    project_capex: str = "0",
    project_expected_saving_per_year: str = "0",
    project_starts_on: str | None = None,
) -> Row:
    """Register an abatement project with stated cost and savings."""
    starts = specs.parse_date(project_starts_on, "starts_on") if project_starts_on else None
    return create_plant_entity(
        store,
        require_actor(actor),
        PROJECT_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(name, "name"),
            "category": specs.require_choice(project_category, PROJECT_CATEGORIES, "category"),
            "status": "proposed",
            "capex_cents": specs.parse_money_cents(project_capex, "capex"),
            "expected_kg_per_year": specs.require_positive(
                project_expected_kg_per_year, "expected_kg_per_year"
            ),
            "expected_saving_cents_per_year": specs.parse_money_cents(
                project_expected_saving_per_year, "expected_saving_per_year"
            ),
            "starts_on": starts.isoformat() if starts else None,
            "completed_on": None,
        },
        get_project,
    )


def _project_totals(store: Store, code: str) -> Row:
    return store.query_one_required(
        "SELECT COUNT(*) AS saving_months, COALESCE(SUM(realised_kg), 0) AS realised_kg,"
        " COALESCE(SUM(saving_cents), 0) AS realised_saving_cents"
        " FROM abatement_savings WHERE project_code = ?",
        (code,),
    )


def _dress_project(project: Row, totals: Row) -> Row:
    capex = int(project["capex_cents"])
    annual = int(project["expected_saving_cents_per_year"])
    realised_cents = int(totals["realised_saving_cents"])
    return {
        **project,
        "capex": specs.format_money(capex),
        "expected_saving_per_year": specs.format_money(annual),
        "payback_years": round(capex / annual, 2) if annual else None,
        "cost_per_kg_year_cents": round(capex / float(project["expected_kg_per_year"]), 2)
        if capex
        else 0.0,
        "saving_months": int(totals["saving_months"]),
        "realised_kg": round(float(totals["realised_kg"]), 3),
        "realised_saving_cents": realised_cents,
        "realised_saving": specs.format_money(realised_cents),
        "capex_recovered_pct": round(100.0 * realised_cents / capex, 1) if capex else None,
    }


def get_project(store: Store, code: str) -> Row:
    project = store.fetch_code("abatement_projects", "abatement project", code)
    return _dress_project(project, _project_totals(store, str(project["code"])))


def list_projects(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    category: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    checked_status = specs.optional_choice(status, PROJECT_STATUSES, "status")
    checked_category = specs.optional_choice(category, PROJECT_CATEGORIES, "category")
    rows = store.query_all(
        "SELECT p.*, COUNT(s.code) AS saving_months,"
        " COALESCE(SUM(s.realised_kg), 0) AS realised_kg,"
        " COALESCE(SUM(s.saving_cents), 0) AS realised_saving_cents"
        " FROM abatement_projects p LEFT JOIN abatement_savings s ON s.project_code = p.code"
        " WHERE (? IS NULL OR p.plant_code = ?) AND (? IS NULL OR p.status = ?)"
        " AND (? IS NULL OR p.category = ?)"
        " GROUP BY p.code ORDER BY p.plant_code, p.code",
        (plant, plant, checked_status, checked_status, checked_category, checked_category),
    )
    dressed = []
    for row in rows:
        totals = {
            key: row.pop(key) for key in ("saving_months", "realised_kg", "realised_saving_cents")
        }
        dressed.append(_dress_project(row, totals))
    return dressed


def set_project_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    project_completed_on: str | None = None,
) -> Row:
    """Move a project through its lifecycle; completion needs a date."""
    actor = require_actor(actor)
    target = specs.require_choice(status, PROJECT_STATUSES, "status")
    completed = (
        specs.parse_date(project_completed_on, "completed_on") if project_completed_on else None
    )
    if target == "complete" and completed is None:
        raise invalid("completed_on", "required when completing a project")
    if target != "complete" and completed is not None:
        raise invalid("completed_on", "only stated on completion")
    with store.transaction():
        project = store.fetch_code("abatement_projects", "abatement project", code)
        specs.require_transition(
            "abatement project", PROJECT_TRANSITIONS, str(project["status"]), target
        )
        if (
            completed is not None
            and project["starts_on"]
            and completed.isoformat() < str(project["starts_on"])
        ):
            raise invalid("completed_on", "must not precede starts_on")
        store.execute(
            "UPDATE abatement_projects SET status = ?, completed_on = ? WHERE code = ?",
            (
                target,
                completed.isoformat() if completed else project["completed_on"],
                project["code"],
            ),
        )
        store.audit(actor, "status", "abatement_project", str(project["code"]), target)
    return get_project(store, str(project["code"]))
