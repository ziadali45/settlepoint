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


def add_run(
    store: Store,
    actor: str | None,
    code: str,
    project_code: str,
    pipe_code: str,
    method: str,
    length_m: float,
    liner_diameter_mm: int,
    *,
    cost: str = "0",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    method = specs.require_choice(method, specs.LINING_METHODS, "method")
    length = specs.require_positive(length_m, "length_m")
    if (
        isinstance(liner_diameter_mm, bool)
        or not isinstance(liner_diameter_mm, int)
        or liner_diameter_mm < 1
    ):
        raise invalid("liner_diameter_mm", "must be a positive whole number")
    cost_cents = specs.parse_money_cents(cost, "cost")
    with store.transaction():
        project = store.fetch_code("lining_projects", "lining project", project_code)
        pipe = store.fetch_code("pipe_segments", "pipe segment", pipe_code)
        if length > float(pipe["length_m"]):
            raise invalid("length_m", "run length exceeds the pipe segment length")
        if liner_diameter_mm > int(pipe["diameter_mm"]):
            raise invalid("liner_diameter_mm", "liner cannot exceed host pipe diameter")
        if store.exists("lining_runs", code):
            raise duplicate("lining run", code)
        store.execute(
            "INSERT INTO lining_runs (code, project_code, pipe_code, method,"
            " length_m, liner_diameter_mm, cost_cents, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'planned', ?)",
            (
                code,
                project["code"],
                pipe["code"],
                method,
                length,
                liner_diameter_mm,
                cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "lining_run", code, str(project["code"]))
    return get_run(store, code)


def get_run(store: Store, code: str) -> dict[str, Any]:
    run = store.fetch_code("lining_runs", "lining run", code)
    tests = list_qa_tests(store, str(run["code"]))
    return {
        **run,
        "cost": specs.format_money(int(run["cost_cents"])),
        "cost_per_metre": specs.format_money(
            round(int(run["cost_cents"]) / float(run["length_m"]))
        ),
        "qa_tests": len(tests),
        "qa_passes": sum(1 for test in tests if test["result"] == "pass"),
    }


def list_runs(
    store: Store, project_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    project = specs.optional_code(project_code, "project")
    outcome = specs.optional_choice(status, specs.LINING_RUN_STATUSES, "status")
    rows = store.query_all(
        "SELECT * FROM lining_runs"
        " WHERE (? IS NULL OR project_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY project_code, code",
        (project, project, outcome, outcome),
    )
    return [get_run(store, str(row["code"])) for row in rows]


def record_qa_test(
    store: Store,
    actor: str | None,
    code: str,
    run_code: str,
    tested_on: str,
    test_kind: str,
    result: str,
    *,
    measured_value: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(tested_on, "tested_on").isoformat()
    kind = specs.require_choice(test_kind, QA_KINDS, "test_kind")
    outcome = specs.require_choice(result, QA_RESULTS, "result")
    with store.transaction():
        run = store.fetch_code("lining_runs", "lining run", run_code)
        if store.exists("lining_qa_tests", code):
            raise duplicate("lining QA test", code)
        store.execute(
            "INSERT INTO lining_qa_tests (code, run_code, tested_on, test_kind,"
            " result, measured_value, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                run["code"],
                day,
                kind,
                outcome,
                measured_value,
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "qa", "lining_run", str(run["code"]), f"{kind} {outcome}")
    return store.fetch_code("lining_qa_tests", "lining QA test", code)


def list_qa_tests(store: Store, run_code: str | None = None) -> list[dict[str, Any]]:
    run = specs.optional_code(run_code, "run")
    return store.query_all(
        "SELECT * FROM lining_qa_tests WHERE (? IS NULL OR run_code = ?)"
        " ORDER BY tested_on DESC, code",
        (run, run),
    )
