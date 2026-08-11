"""Carbon budgets and realised abatement savings.

A budget is one plant's ceiling for one calendar year, optionally
against a stated baseline year figure so the reduction ambition is
explicit rather than implied. The abatement project register lives
in ``carbon_projects``; once a project is running it collects
realised monthly savings here. Variance against actual emissions
lives in ``carbon_ledger``, which owns the measured side.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

BUDGET_STATUSES = ("draft", "active", "closed")
Row = dict[str, Any]
BUDGET_TRANSITIONS = {"draft": ("active", "closed"), "active": ("closed",), "closed": ()}
BUDGET_REGISTRY = entities.Registry("carbon_budgets", "carbon budget", "carbon_budget")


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
