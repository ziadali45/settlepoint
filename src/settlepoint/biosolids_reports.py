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
from settlepoint.store import Store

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
