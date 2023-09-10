"""Pump run hours, starts and efficiency.

Pumps wear by starts as much as by hours, and a pump quietly
losing efficiency shows up first as rising kWh per megalitre
pumped. Daily run logs per pump asset let the summary compare
duty sharing between duty/standby pairs, flag short-cycling
(many starts per run hour), and rank pumps by specific energy so
the worst performer gets attention first.
"""

from __future__ import annotations

from typing import Any

from settlepoint import assets, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

# Starts per run hour above this suggest short-cycling: level
# control hunting or a sump too small for the pump.
SHORT_CYCLE_STARTS_PER_HOUR = 6.0


def record_run(
    store: Store,
    actor: str | None,
    asset_code: str,
    run_date: str,
    run_hours: float,
    *,
    starts: int = 0,
    volume_pumped_m3: float = 0.0,
    energy_kwh: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(run_date, "run_date").isoformat()
    hours = specs.require_non_negative(run_hours, "run_hours")
    if hours > 24:
        raise invalid("run_hours", "a day has at most 24 run hours")
    if isinstance(starts, bool) or not isinstance(starts, int) or starts < 0:
        raise invalid("starts", "must be a non-negative whole number")
    volume = specs.require_non_negative(volume_pumped_m3, "volume_pumped_m3")
    energy = specs.require_non_negative(energy_kwh, "energy_kwh")
    if hours == 0 and (starts or volume or energy):
        raise invalid("run_hours", "starts, volume and energy require run hours")
    with store.transaction():
        asset = assets.get_asset(store, asset_code)
        if asset["kind"] != "pump":
            raise invalid("asset", f"{asset['code']} is a {asset['kind']}, not a pump")
        existing = store.query_one(
            "SELECT 1 AS x FROM pump_runs WHERE asset_code = ? AND run_date = ?",
            (asset["code"], day),
        )
        if existing is not None:
            raise duplicate("pump run", f"{asset['code']}/{day}")
        store.execute(
            "INSERT INTO pump_runs (asset_code, run_date, run_hours, starts,"
            " volume_pumped_m3, energy_kwh) VALUES (?, ?, ?, ?, ?, ?)",
            (asset["code"], day, hours, starts, volume, energy),
        )
        store.audit(actor, "record", "pump", str(asset["code"]), f"{day} {hours:g}h")
    return {
        "asset_code": asset["code"],
        "run_date": day,
        "run_hours": hours,
        "starts": starts,
        "volume_pumped_m3": volume,
        "energy_kwh": energy,
    }


def list_runs(
    store: Store, asset_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    asset = specs.optional_code(asset_code, "asset")
    return store.query_all(
        "SELECT * FROM pump_runs WHERE (? IS NULL OR asset_code = ?)"
        " AND (? IS NULL OR run_date >= ?) AND (? IS NULL OR run_date <= ?)"
        " ORDER BY run_date DESC, asset_code",
        (asset, asset, *specs.optional_date_range(since, until)),
    )


def _pump_totals(
    store: Store, plant_code: str | None, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT a.code AS asset_code, a.name, a.plant_code, a.status,"
        " COUNT(r.run_date) AS days,"
        " COALESCE(SUM(r.run_hours), 0) AS run_hours,"
        " COALESCE(SUM(r.starts), 0) AS starts,"
        " COALESCE(SUM(r.volume_pumped_m3), 0) AS volume_m3,"
        " COALESCE(SUM(r.energy_kwh), 0) AS energy_kwh"
        " FROM assets a LEFT JOIN pump_runs r ON r.asset_code = a.code"
        "   AND (? IS NULL OR r.run_date >= ?) AND (? IS NULL OR r.run_date <= ?)"
        " WHERE a.kind = 'pump' AND (? IS NULL OR a.plant_code = ?)"
        " GROUP BY a.code ORDER BY a.plant_code, a.code",
        (*specs.optional_date_range(since, until), plant, plant),
    )
