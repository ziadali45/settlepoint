"""Sludge logistics run transitions and delivery recording.

Freezing, cancelling and recording delivery actuals against a
run built by ``sludge_logistics_runs``, which keeps run creation
and the greedy build. Only a frozen run takes delivery actuals,
and a run with recorded deliveries cannot cancel.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, invalid
from settlepoint.sludge_logistics_runs import RUN_STATUSES, assignments_of, get_run
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
RUN_TRANSITIONS = {"draft": ("frozen", "cancelled"), "frozen": ("cancelled",), "cancelled": ()}


def transition_run(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Freeze a built draft, or cancel a run with no deliveries.

    Freezing is what makes a run's inputs and assignments the record:
    frozen tonnage holds outlet capacity against later runs, and only
    a frozen run takes delivery actuals.
    """
    actor = require_actor(actor)
    target = specs.require_choice(status, RUN_STATUSES, "status")
    with store.transaction():
        run = store.fetch_code("sludge_logistics_runs", "sludge logistics run", code)
        specs.require_transition(
            "sludge logistics run", RUN_TRANSITIONS, str(run["status"]), target
        )
        rows = assignments_of(store, str(run["code"]))
        if target == "frozen" and not rows:
            raise conflict("an unbuilt run cannot be frozen; build it first")
        if target == "cancelled" and any(row["actual_wet_tonnes"] is not None for row in rows):
            raise conflict("deliveries are recorded; a partly delivered run cannot cancel")
        frozen_at = (
            specs.format_datetime(specs.now_utc()) if target == "frozen" else run["frozen_at"]
        )
        store.execute(
            "UPDATE sludge_logistics_runs SET status = ?, frozen_at = ? WHERE code = ?",
            (target, frozen_at, run["code"]),
        )
        store.audit(actor, "status", "sludge_logistics_run", str(run["code"]), target)
    return get_run(store, str(run["code"]))


def record_delivery(
    store: Store,
    actor: str | None,
    assignment_code: str,
    actual_wet_tonnes: float,
    actual_cost_cents: int,
    delivered_on: str,
) -> Row:
    """Record one delivered load row against a frozen run."""
    actor = require_actor(actor)
    wet = specs.require_positive(actual_wet_tonnes, "actual_wet_tonnes")
    cost = specs.require_non_negative_int(actual_cost_cents, "actual_cost_cents")
    delivered = specs.parse_date(delivered_on, "delivered_on")
    with store.transaction():
        row = store.fetch_code(
            "sludge_logistics_assignments", "sludge logistics assignment", assignment_code
        )
        run = store.fetch_code(
            "sludge_logistics_runs", "sludge logistics run", str(row["run_code"])
        )
        if run["status"] != "frozen":
            raise conflict(f"run is {run['status']}; deliveries need a frozen run")
        if row["status"] != "assigned":
            raise conflict("an unassigned row cannot be delivered")
        if row["actual_wet_tonnes"] is not None:
            raise conflict("delivery already recorded for this assignment")
        monday = specs.parse_date(str(run["week_start"]), "week_start")
        if delivered < monday or delivered > monday + timedelta(days=13):
            raise invalid("delivered_on", "must fall in the run week or the week after")
        store.execute(
            "UPDATE sludge_logistics_assignments SET actual_wet_tonnes = ?,"
            " actual_cost_cents = ?, delivered_on = ? WHERE code = ?",
            (wet, cost, delivered.isoformat(), row["code"]),
        )
        store.audit(actor, "deliver", "sludge_logistics_assignment", str(row["code"]), str(wet))
    return store.fetch_code(
        "sludge_logistics_assignments", "sludge logistics assignment", assignment_code
    )
