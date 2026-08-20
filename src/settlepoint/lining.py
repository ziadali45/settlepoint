"""Sewer lining projects and rehabilitation delivery summaries.

Rehabilitation money is spent metre by metre, so delivery is
tracked at run level in ``lining_runs``: planned length against
installed, cured, tested and accepted length, with QA tests
gating acceptance. This module holds the projects themselves
and the summaries over their runs, naming metres stuck between
stages and spend against budget.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_shapes, plants, ranking, specs
from settlepoint.errors import conflict, invalid
from settlepoint.lining_runs import list_runs
from settlepoint.store import Store, require_actor

PROJECT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("in_progress", "on_hold", "cancelled"),
    "in_progress": ("complete", "on_hold", "cancelled"),
    "on_hold": ("in_progress", "cancelled"),
    "complete": (),
    "cancelled": (),
}


def create_project(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    project_name: str,
    *,
    contractor: str = "",
    budget: str = "0",
    planned_start: str | None = None,
    planned_end: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    project_name = specs.require_text(project_name, "name")
    budget_cents = specs.parse_money_cents(budget, "budget")
    start = specs.parse_date(planned_start, "planned_start") if planned_start else None
    end = specs.parse_date(planned_end, "planned_end") if planned_end else None
    if start and end and end < start:
        raise invalid("planned_end", "must not precede planned_start")
    return entities.create_plant_entity(
        store,
        actor,
        entities.Registry("lining_projects", "lining project", "lining_project"),
        code,
        plant_code,
        {
            "name": project_name,
            "contractor": contractor.strip(),
            "budget_cents": budget_cents,
            "planned_start": start.isoformat() if start else None,
            "planned_end": end.isoformat() if end else None,
            "status": "planned",
        },
        get_project,
    )


def _dress_project(project: dict[str, Any], _latest: entity_shapes.Latest) -> dict[str, Any]:
    return {**project, "budget": specs.format_money(int(project["budget_cents"]))}


def get_project(store: Store, code: str) -> dict[str, Any]:
    project = store.fetch_code("lining_projects", "lining project", code)
    return _dress_project(project, {})


def list_projects(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return entity_shapes.list_plant_entities(
        store,
        "lining_projects",
        specs.LINING_PROJECT_STATUSES,
        _dress_project,
        (),
        plant_code,
        status,
    )


def set_project_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.LINING_PROJECT_STATUSES, "status")
    with store.transaction():
        project = store.fetch_code("lining_projects", "lining project", code)
        specs.require_transition(
            "lining project", PROJECT_TRANSITIONS, str(project["status"]), target
        )
        if target == "complete":
            open_runs = store.query_one_required(
                "SELECT COUNT(*) AS n FROM lining_runs WHERE project_code = ?"
                " AND status NOT IN ('accepted', 'rejected')",
                (project["code"],),
            )
            if int(open_runs["n"]):
                raise conflict("project has runs not yet accepted or rejected")
        store.execute(
            "UPDATE lining_projects SET status = ? WHERE code = ?", (target, project["code"])
        )
        store.audit(actor, "status", "lining_project", str(project["code"]), target)
    return get_project(store, str(project["code"]))


def project_summary(store: Store, project_code: str) -> dict[str, Any]:
    """Metres by stage, spend against budget, stuck runs named."""
    project = get_project(store, project_code)
    runs = list_runs(store, str(project["code"]))
    by_status: dict[str, float] = {}
    for run in runs:
        by_status[str(run["status"])] = by_status.get(str(run["status"]), 0.0) + float(
            run["length_m"]
        )
    planned = ranking.total(runs, "length_m", 1)
    accepted = round(by_status.get("accepted", 0.0), 1)
    spent_cents = sum(int(run["cost_cents"]) for run in runs)
    budget_cents = int(project["budget_cents"])
    return {
        "project_code": project["code"],
        "plant_code": project["plant_code"],
        "status": project["status"],
        "runs": len(runs),
        "planned_metres": planned,
        "metres_by_status": {key: round(value, 1) for key, value in sorted(by_status.items())},
        "accepted_metres": accepted,
        "accepted_pct": ranking.pct(accepted, planned),
        "spent": specs.format_money(spent_cents),
        "budget": project["budget"],
        "budget_used_pct": ranking.pct(spent_cents, budget_cents),
        "over_budget": bool(budget_cents and spent_cents > budget_cents),
        "stuck_runs": [run["code"] for run in runs if run["status"] in ("installed", "cured")],
        "partial": not runs,
    }


def delivery_forecast(store: Store, project_code: str, metres_per_week: float) -> dict[str, Any]:
    """Weeks to finish remaining metres at a stated crew rate."""
    rate = specs.require_positive(metres_per_week, "metres_per_week")
    summary = project_summary(store, project_code)
    remaining = float(summary["planned_metres"]) - float(summary["accepted_metres"])
    return {
        "project_code": summary["project_code"],
        "remaining_metres": round(remaining, 1),
        "metres_per_week": rate,
        "weeks_to_finish": round(remaining / rate, 1) if remaining > 0 else 0.0,
        "accepted_pct": summary["accepted_pct"],
        "partial": summary["partial"],
    }


def rehab_summary(store: Store, plant_code: str) -> dict[str, Any]:
    """All lining delivery at a plant: metres, spend, acceptance."""
    plant = plants.get_plant(store, plant_code)
    projects = list_projects(store, str(plant["code"]))
    summaries = [project_summary(store, str(project["code"])) for project in projects]
    return {
        "plant_code": plant["code"],
        "projects": len(projects),
        "planned_metres": round(sum(float(item["planned_metres"]) for item in summaries), 1),
        "accepted_metres": round(sum(float(item["accepted_metres"]) for item in summaries), 1),
        "over_budget_projects": [item["project_code"] for item in summaries if item["over_budget"]],
        "partial": not projects,
    }
