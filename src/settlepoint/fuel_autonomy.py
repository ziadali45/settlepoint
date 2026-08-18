"""Standby fuel autonomy and per-tank resilience entries.

Autonomy is hours above reserve at a stated load, never hours
to a dry tank presented as usable. Tank entries gather level,
fuel age, quality and problem flags for in-service tanks.
Consumption and quality recording stay in ``fuel_resilience``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import fuel, ranking, specs
from settlepoint.fuel_resilience import quality_verdict
from settlepoint.store import Store

Row = dict[str, Any]
STALE_FUEL_DAYS = 180


def fuel_autonomy(
    store: Store,
    tank_code: str,
    load_pct: float = 75.0,
    target_hours: float = 72.0,
    as_of: str | None = None,
) -> Row:
    """Hours above reserve at a stated load, from the latest dip."""
    reference = specs.as_of_day(as_of)
    target = specs.require_positive(target_hours, "target_hours")
    tank = fuel.get_tank(store, tank_code)
    burn = fuel.burn_at_load_litres_per_hour(tank, load_pct)
    reading = store.query_one(
        "SELECT * FROM fuel_readings WHERE tank_code = ? AND read_on <= ?"
        " ORDER BY read_on DESC, code DESC LIMIT 1",
        (tank["code"], reference.isoformat()),
    )
    since90 = (reference - timedelta(days=90)).isoformat()
    measured = store.query_one_required(
        "SELECT COALESCE(SUM(litres), 0) AS litres, COALESCE(SUM(run_hours), 0) AS hours"
        " FROM fuel_consumption WHERE tank_code = ? AND consumed_on > ? AND consumed_on <= ?",
        (tank["code"], since90, reference.isoformat()),
    )
    level = float(reading["level_litres"]) if reading else None
    usable = level - float(tank["reserve_litres"]) if level is not None else None
    autonomy = max(usable, 0.0) / burn if usable is not None else None
    return {
        "tank_code": tank["code"],
        "plant_code": tank["plant_code"],
        "as_of": reference.isoformat(),
        "load_pct": load_pct,
        "burn_litres_per_hour": round(burn, 2),
        "level_litres": level,
        "read_on": reading["read_on"] if reading else None,
        "reserve_litres": tank["reserve_litres"],
        "usable_litres": round(usable, 2) if usable is not None else None,
        "deficit_litres": round(-usable, 2) if usable is not None and usable < 0 else 0.0,
        "autonomy_hours": round(autonomy, 2) if autonomy is not None else None,
        "autonomy_days": round(autonomy / 24.0, 2) if autonomy is not None else None,
        "hours_to_empty": round(level / burn, 2) if level is not None else None,
        "target_hours": target,
        "meets_target": autonomy is not None and autonomy >= target,
        "measured_burn_litres_per_hour": (
            round(float(measured["litres"]) / float(measured["hours"]), 2)
            if float(measured["hours"]) > 0
            else None
        ),
        "partial": reading is None,
    }


def _latest_by_tank(store: Store, table: str, day_column: str, as_of: str) -> dict[str, Row]:
    """Latest row per tank; table and column are module literals.

    A window function picks the winner in SQL, so history rows
    never load into Python just to be discarded.
    """
    rows = store.query_all(
        f"SELECT * FROM (SELECT *, ROW_NUMBER() OVER ("
        f"PARTITION BY tank_code ORDER BY {day_column} DESC, code DESC"
        f") AS _rank FROM {table} WHERE {day_column} <= ?) WHERE _rank = 1",
        (as_of,),
    )
    return {
        str(row["tank_code"]): {key: value for key, value in row.items() if key != "_rank"}
        for row in rows
    }


def tank_entries(store: Store, plant_code: str | None, as_of: str | None) -> list[Row]:
    """In-service tanks with level, age, quality and problem flags.

    Bulk queries only: tanks, latest reading, latest delivery,
    latest quality test and windowed consumption, however many
    tanks the plant runs.
    """
    reference = specs.as_of_day(as_of)
    day = reference.isoformat()
    tanks = fuel.list_tanks(store, plant_code, "in_service")
    readings = _latest_by_tank(store, "fuel_readings", "read_on", day)
    deliveries = _latest_by_tank(store, "fuel_deliveries", "delivered_on", day)
    quality = _latest_by_tank(store, "fuel_quality_tests", "tested_on", day)
    used_rows = store.query_all(
        "SELECT tank_code,"
        " SUM(CASE WHEN consumed_on > ? THEN litres ELSE 0 END) AS litres_90,"
        " SUM(litres) AS litres_180 FROM fuel_consumption"
        " WHERE consumed_on > ? AND consumed_on <= ? GROUP BY tank_code",
        (
            (reference - timedelta(days=90)).isoformat(),
            (reference - timedelta(days=180)).isoformat(),
            day,
        ),
    )
    used = {str(r["tank_code"]): r for r in used_rows}
    entries = []
    for tank in tanks:
        code = str(tank["code"])
        reading = readings.get(code)
        level = float(reading["level_litres"]) if reading else None
        delivery = deliveries.get(code)
        delivered_on = str(delivery["delivered_on"]) if delivery else None
        delivered = specs.parse_date(delivered_on, "delivered_on") if delivered_on else None
        fuel_age = (reference - delivered).days if delivered else None
        consumption = used.get(code, {"litres_90": 0.0, "litres_180": 0.0})
        turnover = ranking.pct(float(consumption["litres_180"]), level, 2) if level else None
        stale = bool(
            fuel_age is not None
            and fuel_age > STALE_FUEL_DAYS
            and (turnover is None or turnover < 50)
        )
        test = quality.get(code)
        verdict = quality_verdict(test) if test else None
        burn = fuel.burn_at_load_litres_per_hour(tank, 75.0)
        autonomy = (
            max(level - float(tank["reserve_litres"]), 0.0) / burn if level is not None else None
        )
        problems = []
        if reading is None:
            problems.append("no_reading")
        elif (reference - specs.parse_date(str(reading["read_on"]), "read_on")).days > 30:
            problems.append("stale_reading")
        if level is not None and level <= float(tank["reserve_litres"]):
            problems.append("below_reserve")
        elif level is not None and level <= float(tank["reorder_litres"]):
            problems.append("below_reorder")
        if test is None:
            problems.append("quality_never_tested")
        elif verdict is not None and not verdict["passed"]:
            problems.append("quality_failed")
        elif verdict is not None and str(verdict["next_due_on"]) < day:
            problems.append("quality_overdue")
        if delivery is None:
            problems.append("never_delivered")
        if stale:
            problems.append("stale_fuel")
        if autonomy is not None and autonomy < 72:
            problems.append("autonomy_below_72h")
        capacity = float(tank["capacity_litres"])
        level_pct = ranking.pct(level, capacity, 2) if level is not None else None
        entries.append(
            {
                "tank_code": code,
                "plant_code": tank["plant_code"],
                "asset_code": tank["asset_code"],
                "fuel_kind": tank["fuel_kind"],
                "capacity_litres": tank["capacity_litres"],
                "reserve_litres": tank["reserve_litres"],
                "reorder_litres": tank["reorder_litres"],
                "level_litres": level,
                "level_pct_of_capacity": level_pct,
                "read_on": reading["read_on"] if reading else None,
                "autonomy_hours_at_75pct": round(autonomy, 2) if autonomy is not None else None,
                "last_delivery_on": delivery["delivered_on"] if delivery else None,
                "fuel_age_days": fuel_age,
                "consumption_90d_litres": round(float(consumption["litres_90"] or 0.0), 2),
                "turnover_180d_pct": turnover,
                "stale_fuel": stale,
                "quality_tested_on": test["tested_on"] if test else None,
                "quality_passed": verdict["passed"] if verdict else None,
                "quality_next_due_on": verdict["next_due_on"] if verdict else None,
                "unit_cost_cents_per_litre": tank["unit_cost_cents_per_litre"],
                "problems": problems,
            }
        )
    return entries
