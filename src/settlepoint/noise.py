"""Boundary noise monitoring against day/evening/night limits.

Blowers and standby sets are heard beyond the fence, and night
limits bite hardest. Readings record LAeq by period at a named
boundary location with the background level, so the summary can
separate plant contribution from ambient noise and name the
locations and periods that exceed the stated limits.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

LIMITS_DB = {"day": 55.0, "evening": 50.0, "night": 45.0}


def plant_contribution_db(laeq_db: float, background_db: float | None) -> float | None:
    """Logarithmic subtraction of background from the measured level."""
    if background_db is None or laeq_db <= background_db:
        return None
    energy = 10.0 ** (laeq_db / 10.0) - 10.0 ** (background_db / 10.0)
    return round(10.0 * math.log10(energy), 1)


def _assess(row: dict[str, Any]) -> dict[str, Any]:
    limit = LIMITS_DB[str(row["period"])]
    background = float(row["background_db"]) if row["background_db"] is not None else None
    return {
        **row,
        "limit_db": limit,
        "exceedance_db": round(float(row["laeq_db"]) - limit, 1),
        "exceeds": float(row["laeq_db"]) > limit,
        "plant_contribution_db": plant_contribution_db(float(row["laeq_db"]), background),
    }


def record_reading(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    location: str,
    measured_on: str,
    period: str,
    laeq_db: float,
    *,
    background_db: float | None = None,
    source: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    location = specs.require_text(location, "location")
    period = specs.require_choice(period, specs.NOISE_PERIODS, "period")
    day = specs.parse_date(measured_on, "measured_on").isoformat()
    for value, field in ((laeq_db, "laeq_db"), (background_db, "background_db")):
        if value is not None and not 0 <= value <= 140:
            raise invalid(field, "must be between 0 and 140 dB")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("noise_readings", code):
            raise duplicate("noise reading", code)
        store.execute(
            "INSERT INTO noise_readings (code, plant_code, location, measured_on,"
            " period, laeq_db, background_db, source, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                location,
                day,
                period,
                laeq_db,
                background_db,
                source.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "noise", code, f"{location} {period} {laeq_db:g} dB")
    return _assess(store.fetch_code("noise_readings", "noise reading", code))


def list_readings(
    store: Store,
    plant_code: str | None = None,
    period: str | None = None,
    *,
    exceedances_only: bool = False,
) -> list[dict[str, Any]]:
    rows = store.list_rows(
        "noise_readings",
        "measured_on DESC, code",
        {
            "plant_code": specs.optional_code(plant_code, "plant"),
            "period": specs.optional_choice(period, specs.NOISE_PERIODS, "period"),
        },
    )
    assessed = [_assess(row) for row in rows]
    return [row for row in assessed if row["exceeds"]] if exceedances_only else assessed


def noise_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Exceedances by period and location with worst readings named."""
    plant = plants.get_plant(store, plant_code)
    rows = store.query_all(
        "SELECT * FROM noise_readings WHERE plant_code = ?"
        " AND (? IS NULL OR measured_on >= ?) AND (? IS NULL OR measured_on <= ?)"
        " ORDER BY measured_on, code",
        (plant["code"], *specs.optional_date_range(since, until)),
    )
    assessed = [_assess(row) for row in rows]
    by_period = []
    for period in specs.NOISE_PERIODS:
        items = [row for row in assessed if row["period"] == period]
        if items:
            by_period.append(
                {
                    "period": period,
                    "limit_db": LIMITS_DB[period],
                    "readings": len(items),
                    "exceedances": sum(1 for row in items if row["exceeds"]),
                    "max_laeq_db": max(float(row["laeq_db"]) for row in items),
                }
            )
    exceedances = [row for row in assessed if row["exceeds"]]
    worst = max(assessed, key=lambda row: float(row["exceedance_db"]), default=None)
    return {
        "plant_code": plant["code"],
        "since": since,
        "until": until,
        "limits_db": LIMITS_DB,
        "readings": len(assessed),
        "exceedances": exceedances,
        "by_period": by_period,
        "worst_location": worst["location"] if worst and worst["exceeds"] else None,
        "partial": not assessed,
    }
