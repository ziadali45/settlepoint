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


def generator_compliance(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> dict[str, Any]:
    """Per-generator test currency and measured fuel autonomy."""
    reference = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    generator_rows = store.query_all(
        "SELECT code, name, plant_code, status FROM assets WHERE kind = 'generator'"
        " AND (? IS NULL OR plant_code = ?) ORDER BY plant_code, code",
        (plant, plant),
    )
    generators = []
    for asset in generator_rows:
        tests = list_tests(store, str(asset["code"]))
        past = [t for t in tests if str(t["tested_on"]) <= reference.isoformat()]
        successful = [t for t in past if t["successful"]]
        last_success = successful[0] if successful else None
        days_since = (
            (reference - specs.parse_date(str(last_success["tested_on"]), "tested_on")).days
            if last_success
            else None
        )
        latest = past[0] if past else None
        burn_rate = None
        autonomy_hours = None
        if latest and float(latest["fuel_litres"]) > 0 and float(latest["duration_min"]) > 0:
            burn_rate = float(latest["fuel_litres"]) / (float(latest["duration_min"]) / 60.0)
            if latest["fuel_tank_litres"] is not None:
                autonomy_hours = float(latest["fuel_tank_litres"]) / burn_rate
        generators.append(
            {
                **asset,
                "tests": len(past),
                "successful_tests": len(successful),
                "last_test_on": latest["tested_on"] if latest else None,
                "last_successful_on": last_success["tested_on"] if last_success else None,
                "days_since_successful_test": days_since,
                "compliant": bool(days_since is not None and days_since <= TEST_INTERVAL_DAYS),
                "fuel_burn_litres_per_hour": round(burn_rate, 2) if burn_rate else None,
                "fuel_autonomy_hours": round(autonomy_hours, 1) if autonomy_hours else None,
            }
        )
    active = [g for g in generators if g["status"] != "retired"]
    return {
        "plant_code": plant,
        "as_of": reference.isoformat(),
        "interval_days": TEST_INTERVAL_DAYS,
        "min_load_pct": MIN_LOAD_PCT,
        "generators": generators,
        "non_compliant": [g["code"] for g in active if not g["compliant"]],
        "partial": not generators,
    }
