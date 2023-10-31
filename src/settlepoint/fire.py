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


def fire_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Rotation coverage, failed points and the weekly test gap."""
    reference = specs.as_of_day(as_of)
    points = list_call_points(store, plant_code, "active")
    entries = []
    for point in points:
        latest = store.query_one(
            "SELECT tested_on, result, sounder_ok FROM fire_tests"
            " WHERE call_point_code = ? ORDER BY tested_on DESC, code DESC LIMIT 1",
            (point["code"],),
        )
        if latest is None:
            entries.append(
                {
                    **point,
                    "last_tested_on": None,
                    "days_since_test": None,
                    "last_result": None,
                    "rotation_overdue": True,
                }
            )
            continue
        days_since = (reference - specs.parse_date(str(latest["tested_on"]), "tested_on")).days
        entries.append(
            {
                **point,
                "last_tested_on": latest["tested_on"],
                "days_since_test": days_since,
                "last_result": latest["result"],
                "sounder_ok": bool(latest["sounder_ok"]),
                "rotation_overdue": days_since > ROTATION_WINDOW_DAYS,
            }
        )
    plant = specs.optional_code(plant_code, "plant")
    last_any = store.query_one(
        "SELECT MAX(t.tested_on) AS last_on FROM fire_tests t"
        " JOIN fire_call_points p ON p.code = t.call_point_code"
        " WHERE (? IS NULL OR p.plant_code = ?)",
        (plant, plant),
    )
    gap_days = None
    if last_any and last_any["last_on"]:
        gap_days = (reference - specs.parse_date(str(last_any["last_on"]), "tested_on")).days
    next_due = sorted(
        entries,
        key=lambda entry: (entry["days_since_test"] is not None, -(entry["days_since_test"] or 0)),
    )
    return {
        "plant_code": plant,
        "as_of": reference.isoformat(),
        "call_points": entries,
        "rotation_overdue": [e["code"] for e in entries if e["rotation_overdue"]],
        "failed": [e["code"] for e in entries if e["last_result"] == "fail"],
        "next_in_rotation": [e["code"] for e in next_due[:3]],
        "days_since_any_test": gap_days,
        "weekly_test_overdue": bool(gap_days is None or gap_days > WEEKLY_TEST_MAX_GAP_DAYS),
        "partial": not entries,
    }
