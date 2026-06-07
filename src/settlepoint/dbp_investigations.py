"""DBP exceedance investigations at sampling locations.

An investigation is opened against one location for a stated
trigger, worked through its status transitions, and closed only
with a stated resolution and a closing date that does not
precede the day it was opened.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, queries
from settlepoint.store import Store

Row = dict[str, Any]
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
