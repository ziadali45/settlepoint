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

from settlepoint import plants, ranking, specs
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


def advance_run(
    store: Store, actor: str | None, code: str, status: str, *, on_date: str | None = None
) -> dict[str, Any]:
    """Move a run through install/cure/test/accept with QA gating."""
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.LINING_RUN_STATUSES, "status")
    day = specs.parse_date(on_date, "on_date").isoformat() if on_date else None
    with store.transaction():
        run = store.fetch_code("lining_runs", "lining run", code)
        specs.require_transition("lining run", RUN_TRANSITIONS, str(run["status"]), target)
        if target == "accepted":
            passes = [
                test
                for test in list_qa_tests(store, str(run["code"]))
                if test["result"] == "pass" and test["test_kind"] in ("cctv", "pressure")
            ]
            if not passes:
                raise conflict("acceptance needs a passing CCTV or pressure test")
        column = {"installed": "installed_on", "cured": "cured_on"}.get(target)
        if column and day:
            store.execute(
                f"UPDATE lining_runs SET status = ?, {column} = ? WHERE code = ?",
                (target, day, run["code"]),
            )
        else:
            store.execute("UPDATE lining_runs SET status = ? WHERE code = ?", (target, run["code"]))
        store.audit(actor, "status", "lining_run", str(run["code"]), target)
    return get_run(store, str(run["code"]))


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
