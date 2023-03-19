"""Sludge and biosolids handling.

A batch is tracked in wet tonnes and dry-solids percentage; dry tonnes
are what disposal routes charge for and what permits limit, so every
summary reports both. Batches move stored -> digesting -> digested ->
dewatered -> disposed, with rejected as the escape hatch for a batch
that fails quality checks.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, invalid_transition, not_found
from settlepoint.plants import get_plant, get_unit
from settlepoint.store import Store, require_actor

_SLUDGE_SELECT = (
    "SELECT *, ROUND(wet_tonnes * dry_solids_pct / 100.0, 3) AS dry_tonnes FROM sludge_batches"
)


def create_sludge_batch(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    produced_on: str,
    wet_tonnes: float,
    dry_solids_pct: float,
    unit_code: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    produced = specs.parse_date(produced_on, "produced_on")
    wet = specs.require_positive(wet_tonnes, "wet_tonnes")
    dry_pct = specs.require_positive(dry_solids_pct, "dry_solids_pct")
    if dry_pct > 100:
        raise invalid("dry_solids_pct", "must not exceed 100")
    with store.transaction():
        plant = get_plant(store, plant_code)
        unit = get_unit(store, unit_code) if unit_code else None
        if unit is not None and unit["plant_code"] != plant["code"]:
            raise invalid("unit", "belongs to a different plant")
        if store.exists("sludge_batches", code):
            raise duplicate("sludge batch", code)
        store.execute(
            "INSERT INTO sludge_batches"
            " (code, plant_code, unit_code, produced_on, wet_tonnes, dry_solids_pct,"
            "  status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'stored', ?)",
            (
                code,
                plant["code"],
                unit["code"] if unit else None,
                produced.isoformat(),
                wet,
                dry_pct,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sludge_batch", code, f"plant={plant['code']}")
    return get_sludge_batch(store, code)


def get_sludge_batch(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(_SLUDGE_SELECT + " WHERE code = ?", (code,))
    if row is None:
        raise not_found("sludge batch", code)
    return row


def list_sludge_batches(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.SLUDGE_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        _SLUDGE_SELECT + " WHERE (? IS NULL OR plant_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY produced_on DESC, code DESC",
        (plant, plant, status, status),
    )


_SLUDGE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "stored": ("digesting", "dewatered", "disposed", "rejected"),
    "digesting": ("digested", "rejected"),
    "digested": ("dewatered", "disposed", "rejected"),
    "dewatered": ("disposed", "rejected"),
    "disposed": (),
    "rejected": (),
}


def transition_sludge_batch(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    disposal_route: str | None = None,
    disposed_on: str | None = None,
    contractor: str = "",
    cost_cents: int | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.SLUDGE_STATUSES, "status")
    route = (
        specs.require_choice(disposal_route, specs.DISPOSAL_ROUTES, "disposal_route")
        if disposal_route
        else None
    )
    disposed = specs.parse_date(disposed_on, "disposed_on") if disposed_on else None
    if cost_cents is not None and cost_cents < 0:
        raise invalid("cost_cents", "must not be negative")
    contractor = contractor.strip()
    if len(contractor) > 500:
        raise invalid("contractor", "must be at most 500 characters")
    with store.transaction():
        batch = get_sludge_batch(store, code)
        current = str(batch["status"])
        if status not in _SLUDGE_TRANSITIONS[current]:
            raise invalid_transition("sludge batch", current, status)
        if status == "disposed":
            if route is None:
                raise invalid("disposal_route", "disposing a batch requires its route")
            if disposed is None:
                raise invalid("disposed_on", "disposing a batch requires its date")
            produced = specs.parse_date(str(batch["produced_on"]), "produced_on")
            if disposed < produced:
                raise invalid("disposed_on", "must not precede produced_on")
        store.execute(
            "UPDATE sludge_batches SET status = ?,"
            " disposal_route = COALESCE(?, disposal_route),"
            " disposed_on = COALESCE(?, disposed_on),"
            " contractor = CASE WHEN ? != '' THEN ? ELSE contractor END,"
            " cost_cents = COALESCE(?, cost_cents)"
            " WHERE code = ?",
            (
                status,
                route,
                disposed.isoformat() if disposed else None,
                contractor,
                contractor,
                cost_cents,
                batch["code"],
            ),
        )
        store.audit(actor, "status", "sludge_batch", str(batch["code"]), f"{current}->{status}")
    return get_sludge_batch(store, code)


def sludge_summary(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    since_day = specs.parse_date(since, "since") if since else None
    until_day = specs.parse_date(until, "until") if until else None
    if since_day and until_day and until_day < since_day:
        raise invalid("until", "must not precede since")
    params = (
        plant,
        plant,
        since_day.isoformat() if since_day else None,
        since_day.isoformat() if since_day else None,
        until_day.isoformat() if until_day else None,
        until_day.isoformat() if until_day else None,
    )
    where = (
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR produced_on >= ?) AND (? IS NULL OR produced_on <= ?)"
    )
    totals = store.query_one(
        "SELECT COUNT(*) AS batches,"
        " COALESCE(SUM(wet_tonnes), 0) AS wet_tonnes,"
        " COALESCE(SUM(wet_tonnes * dry_solids_pct / 100.0), 0) AS dry_tonnes,"
        " COALESCE(SUM(CASE WHEN status = 'disposed' THEN cost_cents END), 0)"
        "   AS disposal_cost_cents,"
        " COALESCE(SUM(CASE WHEN status = 'disposed'"
        "   THEN wet_tonnes * dry_solids_pct / 100.0 END), 0) AS disposed_dry_tonnes,"
        " SUM(CASE WHEN status NOT IN ('disposed', 'rejected') THEN 1 ELSE 0 END)"
        "   AS open_batches"
        " FROM sludge_batches" + where,
        params,
    )
    assert totals is not None
    by_status = store.query_all(
        "SELECT status, COUNT(*) AS batches,"
        " COALESCE(SUM(wet_tonnes * dry_solids_pct / 100.0), 0) AS dry_tonnes"
        " FROM sludge_batches" + where + " GROUP BY status ORDER BY status",
        params,
    )
    by_route = store.query_all(
        "SELECT disposal_route, COUNT(*) AS batches,"
        " COALESCE(SUM(wet_tonnes * dry_solids_pct / 100.0), 0) AS dry_tonnes,"
        " COALESCE(SUM(cost_cents), 0) AS cost_cents"
        " FROM sludge_batches" + where + " AND disposal_route IS NOT NULL"
        " GROUP BY disposal_route ORDER BY disposal_route",
        params,
    )
    disposed_dry = float(totals["disposed_dry_tonnes"])
    cost = int(totals["disposal_cost_cents"])
    return {
        "plant_code": plant,
        "batches": int(totals["batches"]),
        "wet_tonnes": round(float(totals["wet_tonnes"]), 3),
        "dry_tonnes": round(float(totals["dry_tonnes"]), 3),
        "disposed_dry_tonnes": round(disposed_dry, 3),
        "disposal_cost_cents": cost,
        "cost_per_dry_tonne_cents": round(cost / disposed_dry) if disposed_dry else None,
        "open_batches": int(totals["open_batches"] or 0),
        "by_status": by_status,
        "by_route": by_route,
    }
