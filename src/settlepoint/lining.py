"""Sewer lining and rehabilitation delivery tracking.

Rehabilitation money is spent metre by metre, so delivery is
tracked at run level: planned length against installed, cured,
tested and accepted length, with QA tests gating acceptance.
A run cannot be accepted on an installer's say-so; it needs a
passing CCTV or pressure test after curing, and the project
summary names metres stuck between stages.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

QA_KINDS = ("cctv", "pressure", "thickness", "cure_sample", "air_test")
QA_RESULTS = ("pass", "fail")
PROJECT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("in_progress", "on_hold", "cancelled"),
    "in_progress": ("complete", "on_hold", "cancelled"),
    "on_hold": ("in_progress", "cancelled"),
    "complete": (),
    "cancelled": (),
}
RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("installed", "rejected"),
    "installed": ("cured", "rejected"),
    "cured": ("tested", "rejected"),
    "tested": ("accepted", "rejected"),
    "accepted": (),
    "rejected": (),
}


def create_project(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    *,
    contractor: str = "",
    budget: str = "0",
    planned_start: str | None = None,
    planned_end: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    budget_cents = specs.parse_money_cents(budget, "budget")
    start = specs.parse_date(planned_start, "planned_start") if planned_start else None
    end = specs.parse_date(planned_end, "planned_end") if planned_end else None
    if start and end and end < start:
        raise invalid("planned_end", "must not precede planned_start")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("lining_projects", code):
            raise duplicate("lining project", code)
        store.execute(
            "INSERT INTO lining_projects (code, plant_code, name, contractor,"
            " budget_cents, planned_start, planned_end, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', ?)",
            (
                code,
                plant["code"],
                name,
                contractor.strip(),
                budget_cents,
                start.isoformat() if start else None,
                end.isoformat() if end else None,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "lining_project", code, str(plant["code"]))
    return get_project(store, code)


def get_project(store: Store, code: str) -> dict[str, Any]:
    project = store.fetch_code("lining_projects", "lining project", code)
    return {**project, "budget": specs.format_money(int(project["budget_cents"]))}


def list_projects(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "lining_projects", "plant_code, code", plant_code, status, specs.LINING_PROJECT_STATUSES
    )
    return [get_project(store, str(row["code"])) for row in rows]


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
