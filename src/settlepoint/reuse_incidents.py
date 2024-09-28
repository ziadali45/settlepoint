"""Reuse incidents and the scheme hold they can trigger.

A quality or supply incident can place its scheme on hold in the
same transaction that opens it, so supply cannot continue under a
known problem while paperwork catches up. Closing requires a
date and a resolution; containment is a distinct earlier state.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
INCIDENT_KINDS = ("quality", "supply", "customer", "infrastructure", "other")
INCIDENT_STATUSES = ("open", "contained", "closed")
INCIDENT_TRANSITIONS = {"open": ("contained", "closed"), "contained": ("closed",), "closed": ()}


def create_incident(
    store: Store,
    actor: str | None,
    code: str,
    scheme_code: str,
    opened_on: str,
    incident_severity: str,
    incident_kind: str,
    incident_description: str,
    *,
    incident_hold_scheme: bool = False,
) -> Row:
    """Open a reuse incident, optionally placing the scheme on hold."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(opened_on, "opened_on").isoformat()
    severity = specs.require_choice(incident_severity, specs.INCIDENT_SEVERITIES, "severity")
    kind = specs.require_choice(incident_kind, INCIDENT_KINDS, "kind")
    description = specs.require_text(incident_description, "description")
    with store.transaction():
        scheme = store.fetch_code("reuse_schemes", "reuse scheme", scheme_code)
        if scheme["status"] == "closed":
            raise conflict("a closed scheme cannot take incidents")
        if store.exists("reuse_incidents", code):
            raise duplicate("reuse incident", code)
        store.insert_row(
            "reuse_incidents",
            {
                "code": code,
                "scheme_code": scheme["code"],
                "opened_on": day,
                "severity": severity,
                "kind": kind,
                "description": description,
                "status": "open",
                "closed_on": None,
                "resolution": "",
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        held = False
        if incident_hold_scheme and scheme["status"] == "active":
            store.execute(
                "UPDATE reuse_schemes SET status = 'on_hold', hold_reason = ? WHERE code = ?",
                (f"incident {code}: {description}", scheme["code"]),
            )
            held = True
        store.audit(actor, "incident", "reuse_scheme", str(scheme["code"]), code)
    row = store.fetch_code("reuse_incidents", "reuse incident", code)
    return {**row, "plant_code": scheme["plant_code"], "scheme_held": held}


def list_incidents(
    store: Store, scheme_code: str | None = None, status: str | None = None
) -> list[Row]:
    scheme = specs.optional_code(scheme_code, "scheme")
    checked = specs.optional_choice(status, INCIDENT_STATUSES, "status")
    return store.query_all(
        "SELECT i.*, s.plant_code FROM reuse_incidents i"
        " JOIN reuse_schemes s ON s.code = i.scheme_code"
        " WHERE (? IS NULL OR i.scheme_code = ?) AND (? IS NULL OR i.status = ?)"
        " ORDER BY i.opened_on DESC, i.code",
        (scheme, scheme, checked, checked),
    )


def set_incident_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    incident_closed_on: str | None = None,
    incident_resolution: str = "",
) -> Row:
    """Contain or close an incident; closing states date and resolution."""
    actor = require_actor(actor)
    target = specs.require_choice(status, INCIDENT_STATUSES, "status")
    resolution = specs.optional_text(incident_resolution, "resolution")
    closed_day = (
        specs.parse_date(incident_closed_on, "closed_on").isoformat()
        if incident_closed_on
        else None
    )
    if target == "closed" and (closed_day is None or not resolution):
        raise invalid("resolution", "closing an incident requires closed_on and resolution")
    with store.transaction():
        incident = store.fetch_code("reuse_incidents", "reuse incident", code)
        specs.require_transition(
            "reuse incident", INCIDENT_TRANSITIONS, str(incident["status"]), target
        )
        if closed_day is not None and closed_day < str(incident["opened_on"]):
            raise invalid("closed_on", "must not precede opened_on")
        store.execute(
            "UPDATE reuse_incidents SET status = ?, closed_on = ?, resolution = ? WHERE code = ?",
            (
                target,
                closed_day if target == "closed" else None,
                resolution if target == "closed" else "",
                incident["code"],
            ),
        )
        store.audit(actor, "incident_status", "reuse_incident", str(incident["code"]), target)
    return store.fetch_code("reuse_incidents", "reuse incident", str(incident["code"]))
