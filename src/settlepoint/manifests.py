"""Sludge transfer manifests: the paper trail for every load that leaves.

A manifest is prepared for one batch, travels with the vehicle, and is
closed on delivery with the received weight. The variance between
dispatched and received wet tonnes is reported, not hidden: shrinkage
beyond a few percent means spillage, diversion or a weighing error.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, invalid_transition, not_found
from settlepoint.sludge import get_sludge_batch
from settlepoint.store import Store, require_actor

_MANIFEST_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "prepared": ("in_transit", "cancelled"),
    "in_transit": ("delivered", "rejected"),
    "delivered": (),
    "rejected": (),
    "cancelled": (),
}
# Batches still being processed cannot leave site.
_DISPATCHABLE = ("stored", "digested", "dewatered")


def create_manifest(
    store: Store,
    actor: str | None,
    code: str,
    batch_code: str,
    carrier: str,
    destination: str,
    vehicle: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    carrier = specs.require_text(carrier, "carrier", max_length=200)
    destination = specs.require_text(destination, "destination", max_length=200)
    vehicle = vehicle.strip()
    if len(vehicle) > 100:
        raise invalid("vehicle", "must be at most 100 characters")
    with store.transaction():
        batch = get_sludge_batch(store, batch_code)
        if batch["status"] not in _DISPATCHABLE:
            raise invalid_transition("sludge batch", str(batch["status"]), "dispatched")
        open_manifest = store.query_one(
            "SELECT code FROM sludge_manifests WHERE batch_code = ?"
            " AND status IN ('prepared', 'in_transit')",
            (batch["code"],),
        )
        if open_manifest is not None:
            raise conflict(
                f"batch {batch['code']} already has open manifest {open_manifest['code']}"
            )
        if store.exists("sludge_manifests", code):
            raise duplicate("sludge manifest", code)
        store.execute(
            "INSERT INTO sludge_manifests (code, batch_code, carrier, vehicle, destination,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, 'prepared', ?)",
            (
                code,
                batch["code"],
                carrier,
                vehicle,
                destination,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sludge_manifest", code, f"batch={batch['code']}")
    return get_manifest(store, code)


def get_manifest(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(
        "SELECT m.*, b.plant_code, b.wet_tonnes AS dispatched_wet_tonnes,"
        " b.dry_solids_pct FROM sludge_manifests m"
        " JOIN sludge_batches b ON b.code = m.batch_code WHERE m.code = ?",
        (code,),
    )
    if row is None:
        raise not_found("sludge manifest", code)
    if row["received_wet_tonnes"] is not None:
        dispatched = float(row["dispatched_wet_tonnes"])
        received = float(row["received_wet_tonnes"])
        row["variance_wet_tonnes"] = round(received - dispatched, 3)
        row["variance_pct"] = round(100.0 * (received - dispatched) / dispatched, 2)
    else:
        row["variance_wet_tonnes"] = None
        row["variance_pct"] = None
    return row


def list_manifests(
    store: Store, batch_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    status = specs.optional_choice(status, specs.MANIFEST_STATUSES, "status")
    batch = specs.optional_code(batch_code, "batch")
    return store.query_all(
        "SELECT m.*, b.plant_code FROM sludge_manifests m"
        " JOIN sludge_batches b ON b.code = m.batch_code"
        " WHERE (? IS NULL OR m.batch_code = ?) AND (? IS NULL OR m.status = ?)"
        " ORDER BY m.created_at, m.code",
        (batch, batch, status, status),
    )


def transition_manifest(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    at: str | None = None,
    received_wet_tonnes: float | None = None,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.MANIFEST_STATUSES, "status")
    moment = specs.parse_datetime(at, "at") if at else specs.now_utc()
    received = (
        specs.require_non_negative(received_wet_tonnes, "received_wet_tonnes")
        if received_wet_tonnes is not None
        else None
    )
    note = note.strip()
    if len(note) > 500:
        raise invalid("note", "must be at most 500 characters")
    with store.transaction():
        manifest = get_manifest(store, code)
        current = str(manifest["status"])
        if status not in _MANIFEST_TRANSITIONS[current]:
            raise invalid_transition("sludge manifest", current, status)
        departed = manifest["departed_at"]
        arrived = manifest["arrived_at"]
        if status == "in_transit":
            departed = specs.format_datetime(moment)
        if status in ("delivered", "rejected"):
            if received is None:
                raise invalid("received_wet_tonnes", "closing a manifest requires received weight")
            if departed and moment < specs.parse_datetime(str(departed), "departed_at"):
                raise invalid("at", "must not precede departure")
            arrived = specs.format_datetime(moment)
        store.execute(
            "UPDATE sludge_manifests SET status = ?, departed_at = ?, arrived_at = ?,"
            " received_wet_tonnes = COALESCE(?, received_wet_tonnes),"
            " note = CASE WHEN ? != '' THEN ? ELSE note END WHERE code = ?",
            (status, departed, arrived, received, note, note, manifest["code"]),
        )
        store.audit(
            actor, "status", "sludge_manifest", str(manifest["code"]), f"{current}->{status}"
        )
    return get_manifest(store, code)


def manifest_summary(store: Store, plant_code: str | None = None) -> dict[str, Any]:
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT m.status, COUNT(*) AS manifests,"
        " COALESCE(SUM(b.wet_tonnes), 0) AS dispatched_wet_tonnes,"
        " COALESCE(SUM(m.received_wet_tonnes), 0) AS received_wet_tonnes"
        " FROM sludge_manifests m JOIN sludge_batches b ON b.code = m.batch_code"
        " WHERE (? IS NULL OR b.plant_code = ?) GROUP BY m.status ORDER BY m.status",
        (plant, plant),
    )
    delivered = next((row for row in rows if row["status"] == "delivered"), None)
    variance_pct = None
    if delivered and float(delivered["dispatched_wet_tonnes"]) > 0:
        dispatched = float(delivered["dispatched_wet_tonnes"])
        variance_pct = round(
            100.0 * (float(delivered["received_wet_tonnes"]) - dispatched) / dispatched, 2
        )
    return {
        "plant_code": plant,
        "by_status": rows,
        "manifests": sum(int(row["manifests"]) for row in rows),
        "open_manifests": sum(
            int(row["manifests"]) for row in rows if row["status"] in ("prepared", "in_transit")
        ),
        "delivered_variance_pct": variance_pct,
    }
