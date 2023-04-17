"""Sampling schedules and sample chain-of-custody.

A schedule says a parameter at a point must be sampled every N days;
completing it against a real sample advances the due date from the
sampling day, so late sampling does not silently compress the next
interval. Custody events record every hand-off of a sample bottle,
with its seal and condition, so a result can be traced to the sampler.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def create_schedule(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    point: str,
    parameter: str,
    frequency_days: int,
    starts_on: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    if isinstance(frequency_days, bool) or not isinstance(frequency_days, int):
        raise invalid("frequency_days", "must be a whole number of days")
    if frequency_days < 1 or frequency_days > 366:
        raise invalid("frequency_days", "must be between 1 and 366")
    starts = specs.parse_date(starts_on, "starts_on")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("sampling_schedules", code):
            raise duplicate("sampling schedule", code)
        store.execute(
            "INSERT INTO sampling_schedules (code, plant_code, point, parameter,"
            " frequency_days, starts_on, next_due_on, active, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)",
            (
                code,
                plant["code"],
                point,
                parameter,
                frequency_days,
                starts.isoformat(),
                starts.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sampling_schedule", code, f"{point}/{parameter}")
    return get_schedule(store, code)


def get_schedule(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("sampling_schedules", "sampling schedule", code)


def list_schedules(
    store: Store, plant_code: str | None = None, active_only: bool = False
) -> list[dict[str, Any]]:
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM sampling_schedules"
        " WHERE (? IS NULL OR plant_code = ?) AND (? = 0 OR active = 1)"
        " ORDER BY next_due_on, code",
        (plant, plant, 1 if active_only else 0),
    )
