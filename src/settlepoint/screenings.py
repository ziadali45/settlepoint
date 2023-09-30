"""Screenings, grit and scum removal with disposal cost.

What the inlet works pulls out has to leave again, and its mass
per megalitre treated is a quiet health signal: a rising grit
rate can mean a failing grit trap or a catchment washing in, and
unwashed screenings cost more to dispose of and smell worse.
Loads are logged by kind with washing and destination so the
summary can price each stream and flag unwashed disposal.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor


def record_load(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    kind: str,
    removed_on: str,
    wet_tonnes: float,
    *,
    washed: bool = False,
    destination: str = "",
    cost: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind = specs.require_choice(kind, specs.SCREENINGS_KINDS, "kind")
    day = specs.parse_date(removed_on, "removed_on").isoformat()
    tonnes = specs.require_positive(wet_tonnes, "wet_tonnes")
    cost_cents = specs.parse_money_cents(cost, "cost") if cost is not None else 0
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("screenings_loads", code):
            raise duplicate("screenings load", code)
        store.execute(
            "INSERT INTO screenings_loads (code, plant_code, kind, removed_on,"
            " wet_tonnes, washed, destination, cost_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                kind,
                day,
                tonnes,
                int(washed),
                destination.strip(),
                cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "screenings", code, f"{kind} {tonnes:g} t")
    return get_load(store, code)


def get_load(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("screenings_loads", "screenings load", code)


def list_loads(
    store: Store,
    plant_code: str | None = None,
    kind: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    checked = specs.optional_choice(kind, specs.SCREENINGS_KINDS, "kind")
    return store.query_all(
        "SELECT * FROM screenings_loads WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR kind = ?)"
        " AND (? IS NULL OR removed_on >= ?) AND (? IS NULL OR removed_on <= ?)"
        " ORDER BY removed_on DESC, code",
        (plant, plant, checked, checked, *specs.optional_date_range(since, until)),
    )
