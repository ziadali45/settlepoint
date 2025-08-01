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


def create_project(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    project_name: str,
    project_category: str,
    project_expected_kg_per_year: float,
    *,
    project_capex: str = "0",
    project_expected_saving_per_year: str = "0",
    project_starts_on: str | None = None,
) -> Row:
    """Register an abatement project with stated cost and savings."""
    starts = specs.parse_date(project_starts_on, "starts_on") if project_starts_on else None
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        PROJECT_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(project_name, "name"),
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


def parse_month(value: str, field: str = "month") -> str:
    """A ``YYYY-MM`` month as its first day, refusing anything else."""
    text = value.strip() if isinstance(value, str) else ""
    if len(text) != 7 or text[4] != "-":
        raise invalid(field, "must be a month as YYYY-MM")
    return specs.parse_date(f"{text}-01", field).isoformat()


def record_saving(
    store: Store,
    actor: str | None,
    code: str,
    project_code: str,
    saving_month: str,
    saving_realised_kg: float,
    *,
    saving_amount: str = "0",
    saving_note: str = "",
) -> Row:
    """Record one month of realised savings for a running project."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    month = parse_month(saving_month, "period_month")
    realised = specs.require_non_negative(saving_realised_kg, "realised_kg")
    cents = specs.parse_money_cents(saving_amount, "saving_amount")
    with store.transaction():
        project = store.fetch_code("abatement_projects", "abatement project", project_code)
        if project["status"] not in ("in_progress", "complete"):
            raise conflict(
                f"project {project['code']} is {project['status']}; savings need a running project"
            )
        if project["starts_on"] and month < str(project["starts_on"])[:7] + "-01":
            raise invalid("period_month", "precedes the project start")
        if store.exists("abatement_savings", code):
            raise duplicate("abatement saving", code)
        clash = store.query_one(
            "SELECT code FROM abatement_savings WHERE project_code = ? AND period_month = ?",
            (project["code"], month),
        )
        if clash is not None:
            raise conflict(
                f"{project['code']} already has a saving for {month[:7]} ({clash['code']})"
            )
        store.insert_row(
            "abatement_savings",
            {
                "code": code,
                "project_code": project["code"],
                "period_month": month,
                "realised_kg": realised,
                "saving_cents": cents,
                "note": specs.optional_text(saving_note, "note"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "saving", "abatement_project", str(project["code"]), month[:7])
    expected_monthly = float(project["expected_kg_per_year"]) / 12.0
    return {
        **store.fetch_code("abatement_savings", "abatement saving", code),
        "saving_amount": specs.format_money(cents),
        "expected_monthly_kg": round(expected_monthly, 3),
        "realised_vs_expected_pct": round(100.0 * realised / expected_monthly, 1),
    }


def list_savings(store: Store, project_code: str) -> list[Row]:
    project = store.fetch_code("abatement_projects", "abatement project", project_code)
    rows = store.query_all(
        "SELECT * FROM abatement_savings WHERE project_code = ? ORDER BY period_month, code",
        (project["code"],),
    )
    expected_monthly = float(project["expected_kg_per_year"]) / 12.0
    for row in rows:
        row["saving_amount"] = specs.format_money(int(row["saving_cents"]))
        row["expected_monthly_kg"] = round(expected_monthly, 3)
        row["realised_vs_expected_pct"] = round(
            100.0 * float(row["realised_kg"]) / expected_monthly, 1
        )
    return rows
