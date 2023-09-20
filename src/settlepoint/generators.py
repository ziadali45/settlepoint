"""Standby generator testing and fuel autonomy.

A standby set that has not run on load recently is a hope, not a
backup. Tests record start success, load percentage, whether load
transferred, duration and fuel burn; compliance is a successful
on-load test within the stated interval, and fuel autonomy comes
from the measured burn rate against the tank level recorded at
the latest test.
"""

from __future__ import annotations

from typing import Any

from settlepoint import assets, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

# A successful on-load test at least every 35 days, at 30% load or
# more: light-load running alone does not prove the set.
TEST_INTERVAL_DAYS = 35
MIN_LOAD_PCT = 30.0


def _successful(row: dict[str, Any]) -> bool:
    return (
        bool(row["started_ok"])
        and bool(row["transferred"])
        and float(row["load_pct"]) >= MIN_LOAD_PCT
    )


def record_test(
    store: Store,
    actor: str | None,
    code: str,
    asset_code: str,
    tested_on: str,
    load_pct: float,
    duration_min: float,
    *,
    fuel_litres: float = 0.0,
    fuel_tank_litres: float | None = None,
    started_ok: bool = True,
    transferred: bool = False,
    note: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(tested_on, "tested_on").isoformat()
    if load_pct < 0 or load_pct > 110:
        raise invalid("load_pct", "must be between 0 and 110")
    duration = specs.require_positive(duration_min, "duration_min")
    fuel = specs.require_non_negative(fuel_litres, "fuel_litres")
    tank = (
        specs.require_positive(fuel_tank_litres, "fuel_tank_litres")
        if fuel_tank_litres is not None
        else None
    )
    if transferred and not started_ok:
        raise invalid("transferred", "load cannot transfer if the set did not start")
    with store.transaction():
        asset = assets.get_asset(store, asset_code)
        if asset["kind"] != "generator":
            raise invalid("asset", f"{asset['code']} is a {asset['kind']}, not a generator")
        if store.exists("generator_tests", code):
            raise duplicate("generator test", code)
        store.execute(
            "INSERT INTO generator_tests (code, asset_code, tested_on, load_pct,"
            " duration_min, fuel_litres, fuel_tank_litres, started_ok, transferred,"
            " note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                asset["code"],
                day,
                load_pct,
                duration,
                fuel,
                tank,
                int(started_ok),
                int(transferred),
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "test",
            "generator",
            str(asset["code"]),
            f"{day} load {load_pct:g}% {'ok' if started_ok else 'FAILED TO START'}",
        )
    return get_test(store, code)


def get_test(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("generator_tests", "generator test", code)
    return {**row, "successful": _successful(row)}


def list_tests(
    store: Store, asset_code: str | None = None, *, failures_only: bool = False
) -> list[dict[str, Any]]:
    asset = specs.optional_code(asset_code, "asset")
    rows = store.list_rows("generator_tests", "tested_on DESC, code", {"asset_code": asset})
    evaluated = [{**row, "successful": _successful(row)} for row in rows]
    return [row for row in evaluated if not row["successful"]] if failures_only else evaluated
