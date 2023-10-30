"""Fire alarm weekly testing with call-point rotation.

The weekly test should rotate through call points so every device
is proven over a quarter, not the same convenient point every
week. Tests record result and sounder operation; the summary
names points untested beyond the stated rotation window, points
whose last test failed, and the next points due in rotation.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

ROTATION_WINDOW_DAYS = 91
WEEKLY_TEST_MAX_GAP_DAYS = 10


def create_call_point(
    store: Store, actor: str | None, code: str, plant_code: str, location: str, zone: str
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    location = specs.require_text(location, "location")
    zone = specs.require_text(zone, "zone")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("fire_call_points", code):
            raise duplicate("fire call point", code)
        store.execute(
            "INSERT INTO fire_call_points (code, plant_code, location, zone,"
            " status, created_at) VALUES (?, ?, ?, ?, 'active', ?)",
            (code, plant["code"], location, zone, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "fire_call_point", code, location)
    return get_call_point(store, code)


def get_call_point(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("fire_call_points", "fire call point", code)


def list_call_points(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_rows(
        "fire_call_points",
        "plant_code, zone, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "status": specs.optional_choice(status, specs.CALL_POINT_STATUSES, "status"),
        },
    )


def record_test(
    store: Store,
    actor: str | None,
    code: str,
    call_point_code: str,
    tested_on: str,
    result: str,
    *,
    sounder_ok: bool = True,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    result = specs.require_choice(result, specs.FIRE_TEST_RESULTS, "result")
    day = specs.parse_date(tested_on, "tested_on").isoformat()
    with store.transaction():
        point = get_call_point(store, call_point_code)
        if point["status"] != "active":
            raise conflict(f"call point {point['code']} is {point['status']}")
        if store.exists("fire_tests", code):
            raise duplicate("fire test", code)
        store.execute(
            "INSERT INTO fire_tests (code, call_point_code, tested_on, result,"
            " sounder_ok, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                point["code"],
                day,
                result,
                int(sounder_ok),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "test", "fire_call_point", str(point["code"]), result)
    return store.fetch_code("fire_tests", "fire test", code)
