"""Sewer lining runs and their QA tests.

A run is one lined length of pipe inside a rehabilitation
project (projects and delivery summaries live in ``lining``).
Installed, cured, tested and accepted metres are tracked per
run, and acceptance is gated on a passing CCTV or pressure
test after curing rather than an installer's say-so.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

QA_KINDS = ("cctv", "pressure", "thickness", "cure_sample", "air_test")
QA_RESULTS = ("pass", "fail")
RUN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("installed", "rejected"),
    "installed": ("cured", "rejected"),
    "cured": ("tested", "rejected"),
    "tested": ("accepted", "rejected"),
    "accepted": (),
    "rejected": (),
}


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


def list_qa_tests(store: Store, run_code: str | None = None) -> list[dict[str, Any]]:
    run = specs.optional_code(run_code, "run")
    return store.query_all(
        "SELECT * FROM lining_qa_tests WHERE (? IS NULL OR run_code = ?)"
        " ORDER BY tested_on DESC, code",
        (run, run),
    )
