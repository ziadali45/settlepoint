"""Fuel consumption, quality, autonomy and reorder resilience.

Consumption is judged against the burn expected at the stated
load, so a generator drinking far more than its curve says is
named rather than averaged away. Quality tests pass at or
below 200 ppm water and 24 mg/L sediment; polishing litres are
recorded with the test that prompted them. Autonomy is hours
above reserve at a stated load, never hours to a dry tank
presented as usable.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import entities, fuel, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MAX_WATER_PPM = 200.0
MAX_SEDIMENT_MG_L = 24.0
QUALITY_INTERVAL_DAYS = 180
STALE_FUEL_DAYS = 180


def _consumption_verdict(tank: Row, row: Row) -> Row:
    hours = float(row["run_hours"])
    load = float(row["load_pct"])
    expected = fuel.burn_at_load_litres_per_hour(tank, load) * hours if hours and load else None
    variance = ranking.pct(float(row["litres"]) - expected, expected, 2) if expected else None
    problems = ["excessive_burn"] if variance is not None and variance > 20 else []
    return {
        "burn_litres_per_hour": round(float(row["litres"]) / hours, 2) if hours else None,
        "expected_litres": round(expected, 2) if expected is not None else None,
        "variance_pct": variance,
        **entities.verdict_fields(problems, "expected_burn"),
    }


def record_consumption(
    store: Store,
    actor: str | None,
    code: str,
    tank_code: str,
    consumed_on: str,
    litres: float,
    *,
    run_hours: float = 0.0,
    load_pct: float = 0.0,
    reason: str = "test",
    note: str = "",
) -> Row:
    """Record fuel drawn from a tank, with run hours and load."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    if load_pct < 0 or load_pct > 110:
        raise invalid("load_pct", "must be between 0 and 110")
    values: Row = {
        "consumed_on": specs.parse_date(consumed_on, "consumed_on").isoformat(),
        "litres": specs.require_positive(litres, "litres"),
        "run_hours": specs.require_non_negative(run_hours, "run_hours"),
        "load_pct": load_pct,
        "reason": specs.require_choice(reason, specs.FUEL_CONSUMPTION_REASONS, "reason"),
        "note": specs.optional_text(note, "note"),
    }
    with store.transaction():
        tank = fuel.require_usable_tank(store, tank_code)
        detail = f"{values['consumed_on']} {values['litres']:g}L {values['reason']}"
        fuel.insert_fuel_row(
            store,
            actor,
            "fuel_consumption",
            "fuel consumption",
            code,
            {"tank_code": tank["code"], **values},
            detail,
        )
    return next(c for c in list_consumption(store, str(tank["code"])) if c["code"] == code)


def list_consumption(
    store: Store, tank_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    tank = specs.optional_code(tank_code, "tank")
    rows = store.query_all(
        "SELECT c.*, t.plant_code, t.full_load_burn_litres_per_hour"
        " FROM fuel_consumption c JOIN fuel_tanks t ON t.code = c.tank_code"
        " WHERE (? IS NULL OR c.tank_code = ?)"
        " AND (? IS NULL OR c.consumed_on >= ?) AND (? IS NULL OR c.consumed_on <= ?)"
        " ORDER BY c.consumed_on, c.code",
        (tank, tank, *specs.optional_date_range(since, until)),
    )
    return [{**row, **_consumption_verdict(row, row)} for row in rows]


def quality_verdict(row: Row) -> Row:
    problems = []
    if float(row["water_content_ppm"]) > MAX_WATER_PPM:
        problems.append("water_content_high")
    if float(row["sediment_mg_l"]) > MAX_SEDIMENT_MG_L:
        problems.append("sediment_high")
    due = specs.parse_date(str(row["tested_on"]), "tested_on") + timedelta(
        days=QUALITY_INTERVAL_DAYS
    )
    return {
        "polished": float(row["polished_litres"]) > 0,
        "next_due_on": due.isoformat(),
        **entities.verdict_fields(problems, "passed"),
    }


def record_quality(
    store: Store,
    actor: str | None,
    code: str,
    tank_code: str,
    tested_on: str,
    water_content_ppm: float,
    sediment_mg_l: float,
    *,
    polished_litres: float = 0.0,
    note: str = "",
) -> Row:
    """Record a fuel quality test and any polishing it prompted."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    values: Row = {
        "tested_on": specs.parse_date(tested_on, "tested_on").isoformat(),
        "water_content_ppm": specs.require_non_negative(water_content_ppm, "water_content_ppm"),
        "sediment_mg_l": specs.require_non_negative(sediment_mg_l, "sediment_mg_l"),
        "polished_litres": specs.require_non_negative(polished_litres, "polished_litres"),
        "note": specs.optional_text(note, "note"),
    }
    with store.transaction():
        tank = fuel.require_usable_tank(store, tank_code)
        if float(values["polished_litres"]) > float(tank["capacity_litres"]):
            raise invalid("polished_litres", "cannot exceed tank capacity")
        fuel.insert_fuel_row(
            store,
            actor,
            "fuel_quality_tests",
            "fuel quality test",
            code,
            {"tank_code": tank["code"], **values},
            str(values["tested_on"]),
        )
    return next(q for q in list_quality(store, str(tank["code"])) if q["code"] == code)


def list_quality(
    store: Store, tank_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[Row]:
    tank = specs.optional_code(tank_code, "tank")
    rows = store.query_all(
        "SELECT q.*, t.plant_code FROM fuel_quality_tests q"
        " JOIN fuel_tanks t ON t.code = q.tank_code"
        " WHERE (? IS NULL OR q.tank_code = ?)"
        " AND (? IS NULL OR q.tested_on >= ?) AND (? IS NULL OR q.tested_on <= ?)"
        " ORDER BY q.tested_on, q.code",
        (tank, tank, *specs.optional_date_range(since, until)),
    )
    return [{**row, **quality_verdict(row)} for row in rows]
