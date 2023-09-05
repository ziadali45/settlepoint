"""Odour complaint management.

Odour is the complaint neighbours actually make, and a pattern of
complaints from one source under one wind direction is evidence,
not anecdote. Complaints carry intensity, suspected source and
wind direction; the summary finds hotspots by source, repeats from
the same complainant, and response times from receipt to
investigation and resolution.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "closed"),
    "investigating": ("resolved", "closed"),
    "resolved": ("closed", "investigating"),
    "closed": (),
}


def create_complaint(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    received_at: str,
    *,
    complainant: str = "",
    location: str = "",
    source: str = "unknown",
    intensity: int = 3,
    wind_direction: str = "",
    description: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    received = specs.parse_datetime(received_at, "received_at")
    source = specs.require_choice(source, specs.ODOUR_SOURCES, "source")
    if isinstance(intensity, bool) or not isinstance(intensity, int) or not 1 <= intensity <= 5:
        raise invalid("intensity", "must be an integer between 1 and 5")
    wind = wind_direction.strip().upper()
    if wind and wind.lower() not in specs.WIND_DIRECTIONS and wind not in specs.WIND_DIRECTIONS:
        raise invalid("wind_direction", f"must be one of {', '.join(specs.WIND_DIRECTIONS)}")
    if wind.lower() == "calm":
        wind = "calm"
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("odour_complaints", code):
            raise duplicate("odour complaint", code)
        store.execute(
            "INSERT INTO odour_complaints (code, plant_code, received_at, complainant,"
            " location, source, intensity, wind_direction, description, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)",
            (
                code,
                plant["code"],
                specs.format_datetime(received),
                complainant.strip(),
                location.strip(),
                source,
                intensity,
                wind,
                description.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "odour_complaint", code, f"{source} intensity={intensity}")
    return get_complaint(store, code)


def get_complaint(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("odour_complaints", "odour complaint", code)


def list_complaints(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    source: str | None = None,
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, specs.ODOUR_STATUSES
    )
    filters["source"] = specs.optional_choice(source, specs.ODOUR_SOURCES, "source")
    return store.list_rows("odour_complaints", "received_at DESC, code", filters)


def transition_complaint(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    at: str | None = None,
    resolution: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.ODOUR_STATUSES, "status")
    moment = specs.parse_datetime(at, "at") if at else specs.now_utc()
    with store.transaction():
        complaint = get_complaint(store, code)
        specs.require_transition("odour complaint", _TRANSITIONS, str(complaint["status"]), target)
        received = specs.parse_datetime(str(complaint["received_at"]), "received_at")
        if moment < received:
            raise invalid("at", "must not precede the complaint receipt")
        investigated = complaint["investigated_at"]
        resolved = complaint["resolved_at"]
        if target == "investigating" and investigated is None:
            investigated = specs.format_datetime(moment)
        if target == "resolved":
            if not resolution.strip():
                raise invalid("resolution", "resolving a complaint requires its resolution")
            resolved = specs.format_datetime(moment)
        store.execute(
            "UPDATE odour_complaints SET status = ?, investigated_at = ?,"
            " resolved_at = ?, resolution = CASE WHEN ? != '' THEN ? ELSE resolution END"
            " WHERE code = ?",
            (
                target,
                investigated,
                resolved,
                resolution.strip(),
                resolution.strip(),
                complaint["code"],
            ),
        )
        store.audit(actor, "transition", "odour_complaint", str(complaint["code"]), target)
    return get_complaint(store, code)
