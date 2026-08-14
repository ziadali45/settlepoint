"""Standby fuel autonomy and per-tank resilience entries.

Autonomy is hours above reserve at a stated load, never hours
to a dry tank presented as usable. Tank entries gather level,
fuel age, quality and problem flags for in-service tanks.
Consumption and quality recording stay in ``fuel_resilience``.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import fuel, specs
from settlepoint.store import Store

Row = dict[str, Any]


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
