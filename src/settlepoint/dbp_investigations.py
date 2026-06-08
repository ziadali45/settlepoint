"""DBP exceedance investigations at sampling locations.

An investigation is opened against one location for a stated
trigger, worked through its status transitions, and closed only
with a stated resolution and a closing date that does not
precede the day it was opened.
"""

from __future__ import annotations

from settlepoint import entities, queries, specs
from settlepoint.dbp import Row, get_location
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

INVESTIGATION_TRIGGERS = ("lraa_exceedance", "result_exceedance", "rising_trend", "watchlist")
INVESTIGATION_STATUSES = ("open", "investigating", "action_planned", "closed")
INVESTIGATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("investigating", "closed"),
    "investigating": ("action_planned", "closed"),
    "action_planned": ("closed",),
    "closed": (),
}
INVESTIGATION_REGISTRY = entities.Registry(
    "dbp_investigations", "DBP investigation", "dbp_investigation"
)


def get_investigation(store: Store, code: str) -> Row:
    return queries.code_row(
        store,
        "SELECT i.*, l.plant_code FROM dbp_investigations i"
        " JOIN dbp_locations l ON l.code = i.location_code WHERE i.code = ?",
        "DBP investigation",
        code,
    )


def create_investigation(
    store: Store,
    actor: str | None,
    code: str,
    location_code: str,
    investigation_opened_on: str,
    investigation_trigger: str,
    investigation_owner: str,
) -> Row:
    """Open an exceedance investigation at one location."""
    values = {
        "opened_on": specs.parse_date(investigation_opened_on, "opened_on").isoformat(),
        "trigger_kind": specs.require_choice(
            investigation_trigger, INVESTIGATION_TRIGGERS, "trigger"
        ),
        "owner": specs.require_text(investigation_owner, "owner"),
        "status": "open",
        "resolution": "",
        "closed_on": None,
    }
    return entities.create_child_entity(
        store,
        require_actor(actor),
        INVESTIGATION_REGISTRY,
        specs.require_code(code),
        get_location,
        location_code,
        "location_code",
        values,
        get_investigation,
        audit_prefix="location",
    )


def list_investigations(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    return queries.plant_status_rows(
        store,
        "SELECT i.*, l.plant_code FROM dbp_investigations i"
        " JOIN dbp_locations l ON l.code = i.location_code"
        " WHERE (? IS NULL OR l.plant_code = ?) AND (? IS NULL OR i.status = ?)"
        " ORDER BY i.opened_on, i.code",
        plant_code,
        status,
        INVESTIGATION_STATUSES,
    )


def set_investigation_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    *,
    investigation_resolution: str = "",
    investigation_closed_on: str | None = None,
) -> Row:
    """Move an investigation; closing demands a stated resolution."""
    actor = require_actor(actor)
    target = specs.require_choice(status, INVESTIGATION_STATUSES, "status")
    resolution = specs.optional_text(investigation_resolution, "resolution")
    with store.transaction():
        investigation = get_investigation(store, code)
        specs.require_transition(
            "DBP investigation", INVESTIGATION_TRANSITIONS, str(investigation["status"]), target
        )
        if target == "closed":
            if not resolution:
                raise invalid("resolution", "closing an investigation requires a resolution")
            closed = (
                specs.parse_date(investigation_closed_on, "closed_on")
                if investigation_closed_on
                else specs.as_of_day(None)
            )
            if closed.isoformat() < str(investigation["opened_on"]):
                raise invalid("closed_on", "must not precede opened_on")
            store.execute(
                "UPDATE dbp_investigations SET status = ?, resolution = ?, closed_on = ?"
                " WHERE code = ?",
                (target, resolution, closed.isoformat(), investigation["code"]),
            )
        else:
            store.execute(
                "UPDATE dbp_investigations SET status = ? WHERE code = ?",
                (target, investigation["code"]),
            )
        store.audit(actor, "status", "dbp_investigation", str(investigation["code"]), target)
    return get_investigation(store, str(investigation["code"]))
