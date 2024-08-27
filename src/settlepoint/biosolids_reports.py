"""Biosolids batch release decisions and QA reporting.

A batch is released, held or rejected on the strength of its
latest QA sample: a failed sample cannot be released, a
conditional one needs a stated reason, and a rejected batch is
terminal. Held batches can be released after a passing retest,
and a released batch can be recalled to held. Reports aggregate
verdicts by plant, month and disposal-route cohort, and rank
plants by pass rate, so a route that keeps failing on one metal
shows up as a cohort pattern rather than isolated batches.
"""

from __future__ import annotations

from typing import Any

from settlepoint import biosolids_qa, sludge, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
DECISIONS = ("released", "held", "rejected")
_DECISION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "": DECISIONS,
    "held": ("released", "rejected"),
    "released": ("held",),
    "rejected": (),
}
VERDICTS = ("pass", "conditional", "fail")


def latest_sample(store: Store, batch_code: str) -> Row | None:
    """Most recent sample of a batch, verdict merged, or None."""
    batch = sludge.get_sludge_batch(store, batch_code)
    row = store.query_one(
        "SELECT * FROM biosolids_qa_samples WHERE batch_code = ?"
        " ORDER BY sampled_on DESC, rowid DESC LIMIT 1",
        (batch["code"],),
    )
    return {**row, **biosolids_qa.sample_verdict(row)} if row else None


def list_samples(
    store: Store,
    plant_code: str | None = None,
    batch_code: str | None = None,
    route: str | None = None,
    verdict: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    """QA samples matching the filters, verdict merged into each."""
    plant = specs.optional_code(plant_code, "plant")
    batch = specs.optional_code(batch_code, "batch")
    checked_route = specs.optional_choice(route, specs.DISPOSAL_ROUTES, "route")
    checked_verdict = specs.optional_choice(verdict, VERDICTS, "verdict")
    rows = store.query_all(
        "SELECT * FROM biosolids_qa_samples"
        " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR batch_code = ?)"
        " AND (? IS NULL OR route = ?)"
        " AND (? IS NULL OR sampled_on >= ?) AND (? IS NULL OR sampled_on <= ?)"
        " ORDER BY sampled_on, code",
        (
            plant,
            plant,
            batch,
            batch,
            checked_route,
            checked_route,
            *specs.optional_date_range(since, until),
        ),
    )
    dressed = [{**row, **biosolids_qa.sample_verdict(row)} for row in rows]
    if checked_verdict is not None:
        dressed = [row for row in dressed if row["verdict"] == checked_verdict]
    return dressed


def latest_decision(store: Store, batch_code: str) -> Row | None:
    return store.query_one(
        "SELECT * FROM biosolids_batch_decisions WHERE batch_code = ?"
        " ORDER BY decided_on DESC, rowid DESC LIMIT 1",
        (specs.require_code(batch_code, "batch"),),
    )


def batch_qa(store: Store, batch_code: str) -> Row:
    """QA standing of one batch: verdict, routes it could take, decision."""
    batch = sludge.get_sludge_batch(store, batch_code)
    sample = latest_sample(store, str(batch["code"]))
    decision = latest_decision(store, str(batch["code"]))
    dry_tonnes = float(batch["dry_tonnes"])
    payload: Row = {
        "batch_code": batch["code"],
        "plant_code": batch["plant_code"],
        "batch_status": batch["status"],
        "produced_on": batch["produced_on"],
        "wet_tonnes": batch["wet_tonnes"],
        "dry_tonnes": dry_tonnes,
        "latest_sample": sample,
        "latest_decision": decision,
        "release_state": decision["decision"]
        if decision
        else "awaiting_decision"
        if sample
        else "no_sample",
        "eligible_routes": [],
        "partial": sample is None,
    }
    if sample is not None:
        row = biosolids_qa.get_sample_row(store, str(sample["code"]))
        payload["eligible_routes"] = [
            {
                "route": route,
                "verdict": biosolids_qa.sample_verdict(row, route)["verdict"],
                "worst_parameter": biosolids_qa.sample_verdict(row, route)["worst_parameter"],
            }
            for route in specs.DISPOSAL_ROUTES
        ]
        payload["nitrogen_kg_in_batch"] = round(
            dry_tonnes * float(sample["nitrogen_kg_per_dry_tonne"]), 3
        )
        payload["phosphorus_kg_in_batch"] = round(
            dry_tonnes * float(sample["phosphorus_kg_per_dry_tonne"]), 3
        )
    return payload


def decide_batch(
    store: Store,
    actor: str | None,
    code: str,
    batch_code: str,
    decision: str,
    decided_on: str,
    *,
    reason: str = "",
) -> Row:
    """Release, hold or reject a batch on its latest QA sample."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    target = specs.require_choice(decision, DECISIONS, "decision")
    day = specs.parse_date(decided_on, "decided_on")
    reason = specs.optional_text(reason, "reason")
    with store.transaction():
        batch = sludge.get_sludge_batch(store, batch_code)
        sample = latest_sample(store, str(batch["code"]))
        if sample is None:
            raise conflict(f"batch {batch['code']} has no QA sample to decide on")
        if day < specs.parse_date(str(sample["sampled_on"]), "sampled_on"):
            raise invalid("decided_on", "must not precede the latest sample")
        previous = latest_decision(store, str(batch["code"]))
        current = str(previous["decision"]) if previous else ""
        specs.require_transition("biosolids batch decision", _DECISION_TRANSITIONS, current, target)
        if target == "released" and sample["verdict"] == "fail":
            raise conflict(
                f"batch {batch['code']} failed QA on {sample['worst_parameter']}; cannot release"
            )
        if target == "released" and sample["verdict"] == "conditional" and not reason:
            raise invalid("reason", "releasing a conditional batch requires a stated reason")
        if target == "rejected" and not reason:
            raise invalid("reason", "rejecting a batch requires a stated reason")
        if store.exists("biosolids_batch_decisions", code):
            raise duplicate("biosolids batch decision", code)
        store.execute(
            "INSERT INTO biosolids_batch_decisions"
            " (code, batch_code, sample_code, decision, decided_on, reason, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                batch["code"],
                sample["code"],
                target,
                day.isoformat(),
                reason,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "decide", "biosolids_batch", str(batch["code"]), target)
    row = store.fetch_code("biosolids_batch_decisions", "biosolids batch decision", code)
    return {
        **row,
        "sample_verdict": sample["verdict"],
        "worst_parameter": sample["worst_parameter"],
    }


def list_decisions(
    store: Store, batch_code: str | None = None, decision: str | None = None
) -> list[Row]:
    """Release decisions, optionally for one batch or outcome."""
    batch = specs.optional_code(batch_code, "batch")
    checked = specs.optional_choice(decision, DECISIONS, "decision")
    return store.query_all(
        "SELECT * FROM biosolids_batch_decisions"
        " WHERE (? IS NULL OR batch_code = ?) AND (? IS NULL OR decision = ?)"
        " ORDER BY decided_on, code",
        (batch, batch, checked, checked),
    )
